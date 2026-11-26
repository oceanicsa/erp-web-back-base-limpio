"""
Servicios — tipos inventario / cuentas contables.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction
from django.db.models import Prefetch

from ewoa.contabilidad.constants.clases_documento_tipo_inventario import (
    clases_documento_para_tipo_inventario,
)
from ewoa.contabilidad.constants.regla_documento_soporte import (
    regla_documento_soporte as payload_regla_documento_soporte,
)
from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContableDatoRequeridoError,
    TipoInventarioCuentaContableDatosInvalidosError,
    TipoInventarioCuentaContableEnUsoError,
    TipoInventarioCuentaContableExistenteError,
    TipoInventarioCuentaContableNoEncontradaError,
    TipoInventarioCuentaContablePermissionError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    CLASES_DOCUMENTO_INVENTARIO_VALIDAS,
    CLASES_TIPO_INVENTARIO_PARAMETRIZABLES,
    TEXTO_REGLA_NOTAS_TIPO_INVENTARIO,
    TipoInventarioCuentaContable,
    TipoInventarioTarifaIncCuentaContable,
    TipoInventarioTarifaIvaCuentaContable,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_tarifa_inc import TarifaIncNotFoundError
from ewoa.inventory.errors.errores_tarifa_iva import TasaImpuestoNotFoundError
from ewoa.inventory.errors.errores_tipo_inventario import (
    TipoInventarioInactiveError,
    TipoInventarioNotFoundError,
)
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc, DianTarifaIva
from ewoa.inventory.models.tipo_inventario import TipoDeInventario

CUENTAS_OPCIONALES = (
    "cuenta_contable_devoluciones_descuentos",
    "cuenta_contable_descuentos",
    "cuenta_contable_ibua",
    "cuenta_contable_icui",
    "cuenta_contable_licor",
    "cuenta_contable_cigarrillo",
)


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise TipoInventarioCuentaContableDatoRequeridoError(field=campo)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.view_tipoinventariocuentacontable"
    ):
        raise TipoInventarioCuentaContablePermissionError(action="consultar")


def _obtener_tipo_inventario(tipo_id: Any) -> TipoDeInventario:
    if tipo_id in (None, ""):
        raise TipoInventarioCuentaContableDatoRequeridoError(field="tipo_inventario")
    if isinstance(tipo_id, bool):
        raise TipoInventarioNotFoundError()
    try:
        pk = int(tipo_id)
    except (TypeError, ValueError) as exc:
        raise TipoInventarioNotFoundError() from exc

    tipo = TipoDeInventario.objects.filter(pk=pk).first()
    if tipo is None:
        raise TipoInventarioNotFoundError()
    if not tipo.activo:
        raise TipoInventarioInactiveError()
    return tipo


def _obtener_cuenta_contable(
    cuenta_id: Any, *, field: str = "cuenta_contable"
) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise TipoInventarioCuentaContableDatoRequeridoError(field=field)
    try:
        pk = int(cuenta_id)
    except (TypeError, ValueError) as exc:
        raise PlanDeCuentasNoEncontradaError() from exc

    cuenta = PlanDeCuentas.objects.filter(pk=pk).first()
    if cuenta is None:
        raise PlanDeCuentasNoEncontradaError()
    if not cuenta.activo:
        raise PlanDeCuentasInactivaError()
    if not cuenta.es_tipo_detalle:
        raise PlanDeCuentasTipoMovimientoRequeridaError()
    return cuenta


def _obtener_cuenta_opcional(cuenta_id: Any, *, field: str) -> PlanDeCuentas | None:
    if cuenta_id in (None, ""):
        return None
    return _obtener_cuenta_contable(cuenta_id, field=field)


def _validar_clase_documento(valor: Any) -> int:
    if valor in (None, ""):
        raise TipoInventarioCuentaContableDatoRequeridoError(field="clase_documento")
    if isinstance(valor, bool):
        raise TipoInventarioCuentaContableDatosInvalidosError()
    try:
        clase = int(valor)
    except (TypeError, ValueError) as exc:
        raise TipoInventarioCuentaContableDatosInvalidosError() from exc

    if clase not in CLASES_DOCUMENTO_INVENTARIO_VALIDAS:
        raise TipoInventarioCuentaContableDatosInvalidosError(
            message="El tipo de documento seleccionado no es válido.",
            field="clase_documento",
            solution=(
                "Seleccione un tipo de documento permitido en la lista "
                "de la pantalla."
            ),
        )
    if clase not in CLASES_TIPO_INVENTARIO_PARAMETRIZABLES:
        raise TipoInventarioCuentaContableDatosInvalidosError(
            message=(
                "Solo se parametrizan Factura Venta y Factura Compra. "
                "Documento Soporte hereda las mismas reglas y cuentas de "
                "Factura Compra. Las Notas Crédito y Débito heredan las "
                "cuentas de Factura Venta o Factura Compra. El ingreso de "
                "venta en notas usa la cuenta puente de Devoluciones y "
                "Descuentos configurada en Factura Venta."
            ),
            field="clase_documento",
            solution=(
                "Configure Factura Venta o Factura Compra. No cree filas "
                "para Documento Soporte ni para Nota Crédito/Débito."
            ),
        )
    return clase


def _validar_unicidad(
    tipo_inventario: TipoDeInventario,
    clase_documento: int,
    *,
    exclude_id: int | None = None,
) -> None:
    qs = TipoInventarioCuentaContable.objects.filter(
        tipo_inventario=tipo_inventario,
        clase_documento=clase_documento,
    )
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    if qs.exists():
        raise TipoInventarioCuentaContableExistenteError()


def _obtener_tarifa_iva(tarifa_id: Any) -> DianTarifaIva:
    if tarifa_id in (None, ""):
        raise TipoInventarioCuentaContableDatoRequeridoError(field="tarifa_iva")
    try:
        pk = int(tarifa_id)
    except (TypeError, ValueError) as exc:
        raise TasaImpuestoNotFoundError() from exc

    tarifa = DianTarifaIva.objects.filter(pk=pk).first()
    if tarifa is None:
        raise TasaImpuestoNotFoundError()
    return tarifa


def _obtener_tarifa_inc(tarifa_id: Any) -> DianTarifaInc:
    if tarifa_id in (None, ""):
        raise TipoInventarioCuentaContableDatoRequeridoError(field="tarifa_inc")
    try:
        pk = int(tarifa_id)
    except (TypeError, ValueError) as exc:
        raise TarifaIncNotFoundError() from exc

    tarifa = DianTarifaInc.objects.filter(pk=pk).first()
    if tarifa is None:
        raise TarifaIncNotFoundError()
    return tarifa


def _prefetch_tarifas() -> tuple[Prefetch, Prefetch]:
    return (
        Prefetch(
            "tarifas_iva",
            queryset=TipoInventarioTarifaIvaCuentaContable.objects.select_related(
                "tarifa_iva",
                "cuenta_contable_iva",
                "cuenta_contable_proceso",
                "cuenta_contable_inventario",
                "cuenta_contable_costo",
                "cuenta_contable_devoluciones",
            ),
        ),
        Prefetch(
            "tarifas_inc",
            queryset=TipoInventarioTarifaIncCuentaContable.objects.select_related(
                "tarifa_inc",
                "cuenta_contable",
            ),
        ),
    )


def _queryset_con_relaciones():
    return TipoInventarioCuentaContable.objects.select_related(
        "tipo_inventario",
        "cuenta_contable_proceso",
        "cuenta_contable_devoluciones_descuentos",
        "cuenta_contable_descuentos",
        "cuenta_contable_ibua",
        "cuenta_contable_icui",
        "cuenta_contable_licor",
        "cuenta_contable_cigarrillo",
    ).prefetch_related(*_prefetch_tarifas())


def _cargar_con_relaciones(registro_id: int) -> TipoInventarioCuentaContable:
    return _queryset_con_relaciones().get(pk=registro_id)


def _obtener_registro(registro_id: int) -> TipoInventarioCuentaContable:
    registro = TipoInventarioCuentaContable.objects.filter(pk=registro_id).first()
    if registro is None:
        raise TipoInventarioCuentaContableNoEncontradaError()
    return registro


def _validar_tarifas_iva(items: list | None) -> list[dict]:
    if not items:
        return []
    if not isinstance(items, list):
        raise TipoInventarioCuentaContableDatosInvalidosError(
            message="Las cuentas contables por tarifa de IVA no son válidas.",
            field="tarifas_iva",
            solution="Revise la información de las tarifas de IVA e intente de nuevo.",
        )

    resultado = []
    vistos_iva: set[int] = set()
    for item in items:
        if not isinstance(item, dict):
            raise TipoInventarioCuentaContableDatosInvalidosError(
                message="Las cuentas contables por tarifa de IVA no son válidas.",
                field="tarifas_iva",
                solution=(
                    "Cada tarifa de IVA debe incluir la tarifa y la cuenta "
                    "contable correspondiente."
                ),
            )
        _campo_requerido(item, "tarifa_iva")
        _campo_requerido(item, "cuenta_contable_iva")
        _campo_requerido(item, "cuenta_contable_proceso")
        _campo_requerido(item, "cuenta_contable_inventario")
        _campo_requerido(item, "cuenta_contable_costo")
        tarifa = _obtener_tarifa_iva(item["tarifa_iva"])
        if tarifa.pk in vistos_iva:
            raise TipoInventarioCuentaContableDatosInvalidosError(
                message="Hay tarifas de IVA duplicadas en la configuración.",
                field="tarifas_iva",
                solution="Incluya cada tarifa de IVA una sola vez.",
            )
        vistos_iva.add(tarifa.pk)
        item_resultado = {
            "tarifa_iva": tarifa,
            "cuenta_contable_iva": _obtener_cuenta_contable(
                item["cuenta_contable_iva"],
                field="cuenta_contable_iva",
            ),
            "cuenta_contable_proceso": _obtener_cuenta_contable(
                item["cuenta_contable_proceso"],
                field="cuenta_contable_proceso",
            ),
            "cuenta_contable_inventario": _obtener_cuenta_contable(
                item["cuenta_contable_inventario"],
                field="cuenta_contable_inventario",
            ),
            "cuenta_contable_costo": _obtener_cuenta_contable(
                item["cuenta_contable_costo"],
                field="cuenta_contable_costo",
            ),
            "cuenta_contable_devoluciones": _obtener_cuenta_opcional(
                item.get("cuenta_contable_devoluciones"),
                field="cuenta_contable_devoluciones",
            ),
        }
        resultado.append(item_resultado)
    return resultado


def _validar_tarifas_inc(items: list | None) -> list[dict]:
    if not items:
        return []
    if not isinstance(items, list):
        raise TipoInventarioCuentaContableDatosInvalidosError(
            message="Las cuentas contables por tarifa de INC no son válidas.",
            field="tarifas_inc",
            solution="Revise la información de las tarifas de INC e intente de nuevo.",
        )

    resultado = []
    vistos_inc: set[int] = set()
    for item in items:
        if not isinstance(item, dict):
            raise TipoInventarioCuentaContableDatosInvalidosError(
                message="Las cuentas contables por tarifa de INC no son válidas.",
                field="tarifas_inc",
                solution=(
                    "Cada tarifa de INC debe incluir la tarifa y la cuenta "
                    "contable correspondiente."
                ),
            )
        _campo_requerido(item, "tarifa_inc")
        _campo_requerido(item, "cuenta_contable")
        tarifa = _obtener_tarifa_inc(item["tarifa_inc"])
        if tarifa.pk in vistos_inc:
            raise TipoInventarioCuentaContableDatosInvalidosError(
                message="Hay tarifas de INC duplicadas en la configuración.",
                field="tarifas_inc",
                solution="Incluya cada tarifa de INC una sola vez.",
            )
        vistos_inc.add(tarifa.pk)
        resultado.append(
            {
                "tarifa_inc": tarifa,
                "cuenta_contable": _obtener_cuenta_contable(item["cuenta_contable"]),
            }
        )
    return resultado


def _guardar_tarifas_iva(
    registro: TipoInventarioCuentaContable,
    tarifas: list[dict],
) -> None:
    tarifa_ids = {item["tarifa_iva"].pk for item in tarifas}
    registro.tarifas_iva.exclude(tarifa_iva_id__in=tarifa_ids).delete()
    for item in tarifas:
        defaults = {
            "cuenta_contable_iva": item["cuenta_contable_iva"],
            "cuenta_contable_proceso": item["cuenta_contable_proceso"],
            "cuenta_contable_inventario": item["cuenta_contable_inventario"],
            "cuenta_contable_costo": item["cuenta_contable_costo"],
        }
        if "cuenta_contable_devoluciones" in item:
            defaults["cuenta_contable_devoluciones"] = item[
                "cuenta_contable_devoluciones"
            ]
        TipoInventarioTarifaIvaCuentaContable.objects.update_or_create(
            tipo_inventario_cuenta=registro,
            tarifa_iva=item["tarifa_iva"],
            defaults=defaults,
        )


def _guardar_tarifas_inc(
    registro: TipoInventarioCuentaContable,
    tarifas: list[dict],
) -> None:
    tarifa_ids = {item["tarifa_inc"].pk for item in tarifas}
    registro.tarifas_inc.exclude(tarifa_inc_id__in=tarifa_ids).delete()
    for item in tarifas:
        TipoInventarioTarifaIncCuentaContable.objects.update_or_create(
            tipo_inventario_cuenta=registro,
            tarifa_inc=item["tarifa_inc"],
            defaults={"cuenta_contable": item["cuenta_contable"]},
        )


class TipoInventarioCuentaContableService:
    @staticmethod
    def queryset_listado():
        return _queryset_con_relaciones().filter(
            clase_documento__in=CLASES_TIPO_INVENTARIO_PARAMETRIZABLES
        )

    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def listar_clases_documento(
        *, tipo_inventario_id: int | None = None, clasificacion: int | None = None
    ) -> list[dict]:
        tipo_inventario = None
        if tipo_inventario_id is not None:
            tipo_inventario = (
                TipoDeInventario.objects.filter(pk=tipo_inventario_id)
                .only("tipo_inventario")
                .first()
            )
        clases_permitidas = clases_documento_para_tipo_inventario(
            tipo_inventario,
            clasificacion=clasificacion,
        )
        clases = (
            set(CLASES_DOCUMENTO_INVENTARIO_VALIDAS)
            & set(clases_permitidas)
            & set(CLASES_TIPO_INVENTARIO_PARAMETRIZABLES)
        )
        items = []
        for clase in sorted(clases):
            items.append(
                {
                    "value": clase,
                    "text": TipoDocumentoConstants.get_clase_documento_display(clase),
                }
            )
        return sorted(items, key=lambda x: str(x["text"]).lower())

    @staticmethod
    def regla_notas_tipo_inventario() -> dict:
        """
        Texto fijo informativo NC/ND (sin campo editable para el usuario).
        """
        return {
            "texto": TEXTO_REGLA_NOTAS_TIPO_INVENTARIO,
            "nc_invierte_naturaleza": True,
            "nd_repite_naturaleza": True,
            "hereda_cuenta_de": ["Factura Venta", "Factura Compra"],
            "ingreso_usa_puente_devoluciones_descuentos": True,
        }

    @staticmethod
    def regla_documento_soporte() -> dict:
        return payload_regla_documento_soporte()

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> TipoInventarioCuentaContable:
        _validar_permiso_ver(user)
        _obtener_registro(registro_id)
        return _cargar_con_relaciones(registro_id)

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> TipoInventarioCuentaContable:
        if validar_permiso and (
            user is None
            or not user.has_perm("contabilidad.add_tipoinventariocuentacontable")
        ):
            raise TipoInventarioCuentaContablePermissionError()

        for campo in ("tipo_inventario", "clase_documento", "cuenta_contable_proceso"):
            _campo_requerido(payload, campo)

        tipo_inventario = _obtener_tipo_inventario(payload["tipo_inventario"])
        clase_documento = _validar_clase_documento(payload["clase_documento"])
        cuenta_proceso = _obtener_cuenta_contable(
            payload["cuenta_contable_proceso"],
            field="cuenta_contable_proceso",
        )
        _validar_unicidad(tipo_inventario, clase_documento)

        tarifas_iva = _validar_tarifas_iva(payload.get("tarifas_iva"))
        tarifas_inc = _validar_tarifas_inc(payload.get("tarifas_inc"))

        cuentas_opcionales = {
            campo: _obtener_cuenta_opcional(payload.get(campo), field=campo)
            for campo in CUENTAS_OPCIONALES
            if campo in payload
        }

        try:
            registro = TipoInventarioCuentaContable.objects.create(
                tipo_inventario=tipo_inventario,
                clase_documento=clase_documento,
                cuenta_contable_proceso=cuenta_proceso,
                **cuentas_opcionales,
            )
        except IntegrityError as exc:
            raise TipoInventarioCuentaContableExistenteError() from exc

        _guardar_tarifas_iva(registro, tarifas_iva)
        _guardar_tarifas_inc(registro, tarifas_inc)
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> TipoInventarioCuentaContable:
        if user is None or not user.has_perm(
            "contabilidad.change_tipoinventariocuentacontable"
        ):
            raise TipoInventarioCuentaContablePermissionError(action="modificar")

        registro = _obtener_registro(registro_id)
        update_fields: list[str] = []

        if "tipo_inventario" in payload:
            registro.tipo_inventario = _obtener_tipo_inventario(
                payload["tipo_inventario"]
            )
            update_fields.append("tipo_inventario")

        if "clase_documento" in payload:
            registro.clase_documento = _validar_clase_documento(
                payload["clase_documento"]
            )
            update_fields.append("clase_documento")

        if "cuenta_contable_proceso" in payload:
            registro.cuenta_contable_proceso = _obtener_cuenta_contable(
                payload["cuenta_contable_proceso"],
                field="cuenta_contable_proceso",
            )
            update_fields.append("cuenta_contable_proceso")

        for campo in CUENTAS_OPCIONALES:
            if campo in payload:
                setattr(
                    registro,
                    campo,
                    _obtener_cuenta_opcional(payload.get(campo), field=campo),
                )
                update_fields.append(campo)

        if update_fields:
            _validar_unicidad(
                registro.tipo_inventario,
                registro.clase_documento,
                exclude_id=registro.pk,
            )
            update_fields.append("updated_at")
            try:
                registro.save(update_fields=update_fields)
            except IntegrityError as exc:
                raise TipoInventarioCuentaContableExistenteError() from exc

        if "tarifas_iva" in payload:
            _guardar_tarifas_iva(
                registro,
                _validar_tarifas_iva(payload.get("tarifas_iva")),
            )

        if "tarifas_inc" in payload:
            _guardar_tarifas_inc(
                registro,
                _validar_tarifas_inc(payload.get("tarifas_inc")),
            )

        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser | None,
        registro: TipoInventarioCuentaContable,
    ) -> None:
        if user is None or not user.has_perm(
            "contabilidad.delete_tipoinventariocuentacontable"
        ):
            raise TipoInventarioCuentaContablePermissionError(action="eliminar")

        if TipoInventarioCuentaContableService._registro_en_uso(registro):
            raise TipoInventarioCuentaContableEnUsoError()

        registro.delete()

    @staticmethod
    def _registro_en_uso(registro: TipoInventarioCuentaContable) -> bool:
        for relacion in TipoInventarioCuentaContable._meta.related_objects:
            if relacion.related_model in (
                TipoInventarioTarifaIvaCuentaContable,
                TipoInventarioTarifaIncCuentaContable,
            ):
                continue
            manager = getattr(registro, relacion.get_accessor_name(), None)
            if manager is not None and manager.exists():
                return True
        return False

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_tipoinventariocuentacontable"):
            raise TipoInventarioCuentaContablePermissionError(action="eliminar")

        # Borra solo filas parametrizables (FV/FC), alineado con el listado.
        # Filas legacy DS/NC/ND ya se consolidan en migración 0057.
        qs = TipoInventarioCuentaContable.objects.filter(
            clase_documento__in=CLASES_TIPO_INVENTARIO_PARAMETRIZABLES
        )
        if not qs.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = 0
        no_eliminados = 0
        for registro in qs.iterator():
            if TipoInventarioCuentaContableService._registro_en_uso(registro):
                no_eliminados += 1
                continue
            registro.delete()
            eliminados += 1

        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = TipoInventarioCuentaContableService.eliminar_todos(
            user=request.user
        )
        return {
            "message": (
                "Las configuraciones contables de tipos de inventario se "
                "eliminaron correctamente"
            ),
            "data": resultado,
        }
