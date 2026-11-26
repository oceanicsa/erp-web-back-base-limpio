"""
Resumen de progreso — parametrización contable (hub / wizard / matriz).
"""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.db.models import Prefetch

from ewoa.contabilidad.errors.errores_config_conceptos_venta import (
    ConfigConceptosVentaPermissionError,
)
from ewoa.contabilidad.models.config_conceptos_cxp import ConfigConceptosCxpEmpresa
from ewoa.contabilidad.models.config_conceptos_venta import ConfigConceptosVentaEmpresa
from ewoa.contabilidad.models.config_rete_ica import ConfigReteIcaEmpresa
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.models.gasto_cuenta_contable import (
    EstadoConfiguracionGastoChoices,
)
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.models.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContable,
)
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
    TipoInventarioTarifaIvaCuentaContable,
)
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.services.gasto_cuenta_contable_service import (
    GastoCuentaContableService,
)
from ewoa.contabilidad.services.gasto_retencion_cuenta_contable_service import (
    GastoRetencionCuentaContableService,
)
from ewoa.contabilidad.services.nomina_regla_contable_service import (
    NominaReglaContableService,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.grupo import Grupo

CLASE_FACTURA_VENTA = TipoDocumentoConstants.CLASE_FACTURA_VENTA
CLASE_FACTURA_COMPRA = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
CLASES_GRUPO_RETENCION = (CLASE_FACTURA_VENTA, CLASE_FACTURA_COMPRA)
TOTAL_CONCEPTOS_VENTA = 6
TOTAL_CONCEPTOS_CXP_CARTERA = 2

PERMISOS_VER_RESUMEN = (
    "contabilidad.view_gastocuentacontable",
    "contabilidad.view_formapagocuentacontable",
    "contabilidad.view_tipoinventariocuentacontable",
    "contabilidad.view_configconceptosventaempresa",
    "contabilidad.view_configconceptoscxpempresa",
    "contabilidad.view_nominareglacontable",
)

AREA_KEYS = (
    "tipos-inventario",
    "formas-pago",
    "conceptos-venta",
    "gastos",
    "parametrizacion-grupo",
    "retenciones-gasto",
    "tipos-activo-fijo",
    "reteica-cuentas",
    "retenciones-producto-servicio",
    "pruebas-por-gasto",
    "nomina-reglas",
)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None:
        raise ConfigConceptosVentaPermissionError(action="consultar")
    if any(user.has_perm(perm) for perm in PERMISOS_VER_RESUMEN):
        return
    raise ConfigConceptosVentaPermissionError(action="consultar")


def _finalizar_resumen(
    key: str,
    total: int,
    configuradas: int,
    resumen_texto: str,
    *,
    progreso_estimado: bool = False,
) -> dict:
    pendientes = max(0, total - configuradas)
    return {
        "key": key,
        "total": total,
        "configuradas": configuradas,
        "pendientes": pendientes,
        "resumenTexto": resumen_texto,
        "progresoEstimado": progreso_estimado,
        "completa": total > 0 and pendientes == 0,
        "errorCarga": False,
    }


def _clases_forma_pago(forma: FormaDePago) -> list[int]:
    clases: list[int] = []
    if forma.para_ventas:
        clases.append(CLASE_FACTURA_VENTA)
    if forma.para_compras:
        clases.append(CLASE_FACTURA_COMPRA)
    if clases:
        return clases
    return [CLASE_FACTURA_VENTA, CLASE_FACTURA_COMPRA]


def _grupo_tiene_retefuente_configurada(grupo_id: int) -> bool:
    """
    Alineado con matriz: RF decl + no decl en FV y FC.
    """
    for clase in CLASES_GRUPO_RETENCION:
        registro = (
            TipoInventarioRetencionCuentaContable.objects.filter(
                grupo_id=grupo_id,
                clase_documento=clase,
            )
            .only(
                "cuenta_retefuente_declarante_id",
                "cuenta_retefuente_no_declarante_id",
            )
            .first()
        )
        if registro is None:
            return False
        if (
            registro.cuenta_retefuente_declarante_id is None
            or registro.cuenta_retefuente_no_declarante_id is None
        ):
            return False
    return True


class ParametrosContablesResumenService:
    @staticmethod
    def resumen(user: AbstractUser | None) -> dict:
        _validar_permiso_ver(user)

        areas = [
            ParametrosContablesResumenService._contar_tipos_inventario(),
            ParametrosContablesResumenService._contar_formas_pago(),
            ParametrosContablesResumenService._contar_conceptos_venta(),
            ParametrosContablesResumenService._contar_gastos(user),
            ParametrosContablesResumenService._contar_grupos_retencion(user),
            ParametrosContablesResumenService._contar_retenciones_gasto(user),
            ParametrosContablesResumenService._contar_tipos_activo_fijo(),
            ParametrosContablesResumenService._contar_reteica(),
            ParametrosContablesResumenService._contar_conceptos_producto(user),
            ParametrosContablesResumenService._contar_pruebas_por_gasto(user),
            ParametrosContablesResumenService._contar_nomina_reglas(),
        ]

        total_reglas = sum(area["total"] for area in areas)
        reglas_configuradas = sum(area["configuradas"] for area in areas)
        porcentaje = (
            0
            if total_reglas == 0
            else round((reglas_configuradas / total_reglas) * 100)
        )

        return {
            "areas": areas,
            "totalReglas": total_reglas,
            "reglasConfiguradas": reglas_configuradas,
            "porcentaje": porcentaje,
        }

    @staticmethod
    def _contar_tipos_inventario() -> dict:
        key = "tipos-inventario"
        registros = (
            TipoInventarioCuentaContable.objects.prefetch_related(
                Prefetch(
                    "tarifas_iva",
                    queryset=TipoInventarioTarifaIvaCuentaContable.objects.only("id"),
                )
            )
            .only("id")
            .all()
        )
        total = registros.count()
        if total == 0:
            return _finalizar_resumen(
                key,
                0,
                0,
                "Aún no hay cuentas configuradas por tipo de inventario",
                progreso_estimado=True,
            )

        configuradas = sum(1 for reg in registros if reg.tarifas_iva.exists())
        pendientes = total - configuradas
        resumen = (
            f"{total} configuraciones de inventario completadas"
            if pendientes == 0
            else (
                f"{configuradas} de {total} configuraciones completadas — "
                f"{pendientes} pendientes"
            )
        )
        return _finalizar_resumen(
            key, total, configuradas, resumen, progreso_estimado=True
        )

    @staticmethod
    def _contar_formas_pago() -> dict:
        key = "formas-pago"
        formas = list(
            FormaDePago.objects.filter(activo=True)
            .exclude(descripcion="")
            .only("id", "para_ventas", "para_compras")
        )
        reglas = set(
            FormaPagoCuentaContable.objects.values_list(
                "forma_pago_id", "clase_documento"
            )
        )

        total = 0
        configuradas = 0
        for forma in formas:
            for clase in _clases_forma_pago(forma):
                total += 1
                if (forma.id, clase) in reglas:
                    configuradas += 1

        pendientes = total - configuradas
        if total == 0:
            resumen = "Sin formas de pago activas"
        elif pendientes == 0:
            resumen = f"{len(formas)} formas de pago configuradas"
        else:
            resumen = (
                f"{configuradas} de {total} combinaciones forma/clase — "
                f"{pendientes} pendientes"
            )
        return _finalizar_resumen(key, total, configuradas, resumen)

    @staticmethod
    def _contar_conceptos_venta() -> dict:
        key = "conceptos-venta"
        registro_cv = (
            ConfigConceptosVentaEmpresa.objects.select_related(
                "cuenta_propina",
                "cuenta_bolsa",
                "cuenta_domicilio",
                "cuenta_flete",
                "cuenta_ajuste_al_peso",
                "cuenta_anticipo_cliente",
            )
            .order_by("id")
            .first()
        )
        registro_cc = (
            ConfigConceptosCxpEmpresa.objects.select_related(
                "cuenta_ajuste_al_peso",
                "cuenta_anticipo_proveedor",
            )
            .order_by("id")
            .first()
        )
        configuradas = 0
        if registro_cv is not None:
            for campo in (
                "cuenta_propina_id",
                "cuenta_bolsa_id",
                "cuenta_domicilio_id",
                "cuenta_flete_id",
                "cuenta_ajuste_al_peso_id",
                "cuenta_anticipo_cliente_id",
            ):
                if getattr(registro_cv, campo) is not None:
                    configuradas += 1
        if registro_cc is not None:
            for campo in (
                "cuenta_ajuste_al_peso_id",
                "cuenta_anticipo_proveedor_id",
            ):
                if getattr(registro_cc, campo) is not None:
                    configuradas += 1

        total = TOTAL_CONCEPTOS_VENTA + TOTAL_CONCEPTOS_CXP_CARTERA
        pendientes = total - configuradas
        resumen = (
            "Conceptos de venta configurados"
            if pendientes == 0
            else (
                f"{configuradas} de {total} conceptos — "
                f"{pendientes} pendiente{'s' if pendientes != 1 else ''}"
            )
        )
        return _finalizar_resumen(key, total, configuradas, resumen)

    @staticmethod
    def _contar_gastos(user: AbstractUser | None) -> dict:
        key = "gastos"
        filas = GastoCuentaContableService.listar_catalogo(
            user=user,
            params={"activo": "true"},
        )
        total = len(filas)
        configuradas = sum(
            1
            for fila in filas
            if fila["estado_configuracion"]
            == EstadoConfiguracionGastoChoices.CONFIGURADO
        )
        pendientes = total - configuradas
        if total == 0:
            resumen = "Sin gastos activos en el catálogo"
        elif pendientes == 0:
            resumen = f"{total} categorías con cuenta asignada"
        else:
            resumen = (
                f"{configuradas} de {total} categorías con cuenta — "
                f"{pendientes} pendientes"
            )
        return _finalizar_resumen(key, total, configuradas, resumen)

    @staticmethod
    def _contar_grupos_retencion(user: AbstractUser | None) -> dict:
        key = "parametrizacion-grupo"
        del user
        grupos_ids = list(
            Grupo.objects.filter(activo=True).values_list("id", flat=True)
        )
        total = len(grupos_ids)
        configuradas = sum(
            1
            for grupo_id in grupos_ids
            if _grupo_tiene_retefuente_configurada(grupo_id)
        )
        pendientes = total - configuradas
        if total == 0:
            resumen = "Sin grupos de producto activos"
        elif pendientes == 0:
            resumen = f"{total} grupos con cuentas de retención"
        else:
            resumen = (
                f"{configuradas} de {total} grupos configurados — "
                f"{pendientes} pendientes"
            )
        return _finalizar_resumen(
            key, total, configuradas, resumen, progreso_estimado=True
        )

    @staticmethod
    def _contar_retenciones_gasto(user: AbstractUser | None) -> dict:
        return ParametrosContablesResumenService._contar_catalogo_gasto_retencion(
            user,
            key="retenciones-gasto",
            modo="cuentas",
        )

    @staticmethod
    def _contar_pruebas_por_gasto(user: AbstractUser | None) -> dict:
        return ParametrosContablesResumenService._contar_catalogo_gasto_retencion(
            user,
            key="pruebas-por-gasto",
            modo="conceptos",
        )

    @staticmethod
    def _contar_nomina_reglas() -> dict:
        key = "nomina-reglas"
        datos = NominaReglaContableService.resumen()
        total = int(datos["total_reglas"])
        configuradas = int(datos["configuradas"])
        pendientes = total - configuradas
        if total == 0:
            resumen = "Sin centros de costo activos para reglas de nómina"
        elif pendientes == 0:
            resumen = f"{total} reglas de nómina configuradas"
        else:
            resumen = (
                f"{configuradas} de {total} reglas concepto × CC — "
                f"{pendientes} pendientes"
            )
        return _finalizar_resumen(key, total, configuradas, resumen)

    @staticmethod
    def _contar_catalogo_gasto_retencion(
        user: AbstractUser | None,
        *,
        key: str,
        modo: str,
    ) -> dict:
        filas = GastoRetencionCuentaContableService.listar_catalogo(
            user=user,
            params={"activo": "true"},
        )
        total = len(filas)
        if modo == "conceptos":
            configuradas = sum(
                1 for fila in filas if fila.get("concepto_retencion") is not None
            )
            etiqueta = "gastos con concepto"
        else:
            configuradas = sum(
                1
                for fila in filas
                if fila.get("estado_configuracion")
                == EstadoConfiguracionGastoChoices.CONFIGURADO
            )
            etiqueta = "gastos con cuentas de retención"

        pendientes = total - configuradas
        if total == 0:
            resumen = "Sin gastos activos en el catálogo"
        elif pendientes == 0:
            resumen = f"{total} {etiqueta}"
        else:
            resumen = f"{configuradas} de {total} {etiqueta} — {pendientes} pendientes"
        return _finalizar_resumen(key, total, configuradas, resumen)

    @staticmethod
    def _contar_tipos_activo_fijo() -> dict:
        key = "tipos-activo-fijo"
        tipos_activos = list(
            ReglaDepreciacionActivoFijo.objects.filter(activo=True).values_list(
                "id", flat=True
            )
        )
        completos = set(
            TipoActivoFijoCuentaContable.objects.filter(
                cuenta_contable_activo__isnull=False,
                cuenta_contable_iva__isnull=False,
            ).values_list("tipo_activo_fijo_id", flat=True)
        )
        total = len(tipos_activos)
        configuradas = sum(1 for tipo_id in tipos_activos if tipo_id in completos)
        pendientes = total - configuradas
        if total == 0:
            resumen = "Sin tipos de activo fijo activos"
        elif pendientes == 0:
            resumen = f"{total} tipos de activo con cuentas de compra"
        else:
            resumen = (
                f"{configuradas} de {total} tipos configurados — "
                f"{pendientes} pendientes"
            )
        return _finalizar_resumen(key, total, configuradas, resumen)

    @staticmethod
    def _contar_reteica() -> dict:
        key = "reteica-cuentas"
        registro = ConfigReteIcaEmpresa.objects.order_by("id").first()
        total = 2
        configuradas = 0
        if registro is not None:
            if registro.cuenta_reteica_fc_id is not None:
                configuradas += 1
            if registro.cuenta_reteica_fv_id is not None:
                configuradas += 1
        pendientes = total - configuradas
        resumen = (
            "Cuentas de compras y ventas configuradas"
            if pendientes == 0
            else (
                f"{configuradas} de {total} cuentas ReteICA — "
                f"{pendientes} pendiente{'s' if pendientes != 1 else ''}"
            )
        )
        return _finalizar_resumen(key, total, configuradas, resumen)

    @staticmethod
    def _contar_conceptos_producto(user: AbstractUser | None) -> dict:
        key = "retenciones-producto-servicio"
        del user
        grupos_ids = list(
            Grupo.objects.filter(activo=True).values_list("id", flat=True)
        )
        total = len(grupos_ids)
        con_concepto = set(
            TipoInventarioRetencionCuentaContable.objects.filter(
                grupo_id__in=grupos_ids,
                concepto_retencion__isnull=False,
            ).values_list("grupo_id", flat=True)
        )
        configuradas = len(con_concepto)
        pendientes = total - configuradas
        if total == 0:
            resumen = "Sin grupos de producto activos"
        elif pendientes == 0:
            resumen = f"{total} grupos con concepto de retención"
        else:
            resumen = (
                f"{configuradas} de {total} grupos con concepto — "
                f"{pendientes} pendientes"
            )
        return _finalizar_resumen(
            key, total, configuradas, resumen, progreso_estimado=True
        )
