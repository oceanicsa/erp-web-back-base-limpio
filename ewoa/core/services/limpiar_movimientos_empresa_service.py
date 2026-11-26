"""Limpieza masiva de movimientos transaccionales de una empresa (implementación).

Invocado desde erp-web-admin-back vía API interna con token de servicio. Conserva
documentos enviados a la DIAN y saldos iniciales (CxC, CxP, inventario SINV,
contabilidad). Tras borrar documentos de inventario, elimina filas huérfanas en tablas
de saldo de inventario (no toca maestros de producto).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List

from django.db import transaction
from django.db.models import Q, QuerySet

from ewoa.audit.internal_api_context import sin_actor_auditoria
from ewoa.contabilidad.constants.saldos_contabilidad_importacion_constants import (
    CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.importacion_saldos_contabilidad import (
    ImportacionSaldosContabilidadEjecucion,
)
from ewoa.core.errors.limpiar_movimientos_errors import (
    LimpiarMovimientosBdNoDisponibleError,
    LimpiarMovimientosEjecucionError,
    LimpiarMovimientosEmpresaNoEncontradaError,
    LimpiarMovimientosError,
    LimpiarMovimientosSinMovimientosError,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.core.services.limpiar_saldos_inventario_tras_movimientos_service import (
    LimpiarSaldosInventarioTrasMovimientosService,
)
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.cxc.models.recibo import ReciboCaja, ReciboCuentaBancaria, ReciboFacturaPagada
from ewoa.cxp.models.egreso_pago import (
    EgresoCuentaBancaria,
    EgresoObligacionPagada,
    EgresoPago,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

logger = logging.getLogger(__name__)

_CONFIG_PROTEGIDA_LIMPIEZA = (
    "tarifa_bolsa",
    "empresa_maneja_bolsa",
)

_SALDO_INICIAL_CLASES = (
    TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
    TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP,
)


# pylint: disable=too-many-instance-attributes
@dataclass
class LimpiezaContadores:
    recibos_cxc: int = 0
    egresos_cxp: int = 0
    recibos_pos_ingreso: int = 0
    recibos_pos_egreso: int = 0
    dias_pos_control: int = 0
    documentos_contabilidad: int = 0
    documentos_inventario: int = 0
    eventos_cola: int = 0
    documentos_conservados_dian: int = 0
    documentos_conservados_saldo_inicial: int = 0
    documentos_contabilidad_conservados: int = 0
    saldos_producto_inventario: int = 0
    saldos_producto_log_inventario: int = 0
    tmp_saldos_verificacion: int = 0

    def total_eliminados(self) -> int:
        return (
            self.recibos_cxc
            + self.egresos_cxp
            + self.recibos_pos_ingreso
            + self.recibos_pos_egreso
            + self.dias_pos_control
            + self.documentos_contabilidad
            + self.documentos_inventario
            + self.eventos_cola
            + self.saldos_producto_inventario
            + self.saldos_producto_log_inventario
            + self.tmp_saldos_verificacion
        )

    def as_dict(self) -> Dict[str, Any]:
        return {
            "eliminados": {
                "recibos_cxc": self.recibos_cxc,
                "egresos_cxp": self.egresos_cxp,
                "recibos_pos_ingreso": self.recibos_pos_ingreso,
                "recibos_pos_egreso": self.recibos_pos_egreso,
                "dias_pos_control": self.dias_pos_control,
                "documentos_contabilidad": self.documentos_contabilidad,
                "documentos_inventario": self.documentos_inventario,
                "eventos_cola": self.eventos_cola,
                "saldos_producto_inventario": self.saldos_producto_inventario,
                "saldos_producto_log_inventario": (self.saldos_producto_log_inventario),
                "tmp_saldos_verificacion": self.tmp_saldos_verificacion,
                "total": self.total_eliminados(),
            },
            "conservados": {
                "documentos_dian_enviados": self.documentos_conservados_dian,
                "documentos_saldo_inicial": self.documentos_conservados_saldo_inicial,
                "documentos_contabilidad_saldos_iniciales": (
                    self.documentos_contabilidad_conservados
                ),
            },
        }


class LimpiarMovimientosEmpresaService:
    """
    Orquesta preview y ejecución de limpieza en la BD tenant.
    """

    @classmethod
    def preview(cls, empresa_id: int) -> Dict[str, Any]:
        with cls._tenant_context(empresa_id):
            contadores = cls._construir_resumen(empresa_id)
            return {
                "empresa_id": empresa_id,
                "tiene_movimientos": contadores.total_eliminables() > 0,
                "resumen": contadores.as_preview(),
            }

    @classmethod
    def ejecutar(cls, empresa_id: int) -> Dict[str, Any]:
        with cls._tenant_context(empresa_id):
            with sin_actor_auditoria():
                return cls._ejecutar_en_tenant(empresa_id)

    @classmethod
    def _ejecutar_en_tenant(cls, empresa_id: int) -> Dict[str, Any]:
        resumen_previo = cls._construir_resumen(empresa_id)
        if resumen_previo.total_eliminables() == 0:
            raise LimpiarMovimientosSinMovimientosError()

        contadores = LimpiezaContadores(
            documentos_conservados_dian=resumen_previo.documentos_conservados_dian,
            documentos_conservados_saldo_inicial=(
                resumen_previo.documentos_conservados_saldo_inicial
            ),
            documentos_contabilidad_conservados=(
                resumen_previo.documentos_contabilidad_conservados
            ),
        )

        db_alias = resolve_tenant_db_alias()
        config_protegida = cls._snapshot_configuraciones_protegidas()
        try:
            with transaction.atomic(using=db_alias):
                cls._eliminar_recibos_cxc(contadores)
                cls._eliminar_egresos_cxp(contadores)
                cls._eliminar_recibos_pos(contadores)
                cls._eliminar_controles_diario_pos(contadores)
                cls._eliminar_documentos_contabilidad(contadores)
                cls._eliminar_eventos_cola(contadores, empresa_id)
                cls._eliminar_documentos_inventario(contadores)
                cls._limpiar_tablas_saldo_inventario(contadores, empresa_id)
                cls._restaurar_configuraciones_protegidas(config_protegida)
        except LimpiarMovimientosError:
            raise
        except Exception as exc:
            logger.exception(
                "Limpieza movimientos falló empresa_id=%s: %s", empresa_id, exc
            )
            raise LimpiarMovimientosEjecucionError(
                mensaje=(
                    "Ocurrió un error inesperado al limpiar los movimientos "
                    "de la empresa."
                ),
                solucion=(
                    "La operación se detuvo y no se aplicaron cambios. "
                    "Intente nuevamente o contacte a soporte."
                ),
            ) from exc

        return {
            "empresa_id": empresa_id,
            "message": (
                "Limpieza de movimientos completada correctamente. "
                "Se conservaron los documentos enviados a la DIAN "
                "y los saldos iniciales."
            ),
            "resultado": contadores.as_dict(),
        }

    # ------------------------------------------------------------------ context

    @classmethod
    def _tenant_context(cls, empresa_id: int):
        return _TenantDbContext(empresa_id)

    @classmethod
    def _validar_empresa_existe(cls, empresa_id: int) -> None:
        if (
            not SuscriptorEmpresa.objects.using("default")
            .filter(pk=empresa_id)
            .exists()
        ):
            raise LimpiarMovimientosEmpresaNoEncontradaError()

    @staticmethod
    def _mapear_error_resolver(exc: ValueError) -> None:
        mensaje = str(exc).lower()
        if "no encontrada" in mensaje:
            raise LimpiarMovimientosEmpresaNoEncontradaError() from exc
        if (
            "sin bd_schema" in mensaje
            or "marcada como eliminada" in mensaje
            or "eliminada" in mensaje
        ):
            raise LimpiarMovimientosBdNoDisponibleError() from exc
        raise LimpiarMovimientosBdNoDisponibleError() from exc

    # ------------------------------------------------------------------ queries

    @classmethod
    def _qs_documentos_electronicos_protegidos(cls) -> QuerySet:
        return DocumentoElectronico.objects.filter(
            Q(
                estado_envio__in=(
                    EstadoEnvioChoices.ENVIADO,
                    EstadoEnvioChoices.ENVIANDO,
                )
            )
            | (Q(cufe__isnull=False) & ~Q(cufe=""))
        )

    @classmethod
    def _filtro_documentos_saldo_inicial_inventario(cls) -> Q:
        return Q(
            tipo_de_documento__codigo=(
                TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO
            )
        )

    @classmethod
    def _qs_documentos_protegidos(cls) -> QuerySet:
        dian_ids = cls._qs_documentos_electronicos_protegidos().values("documento_id")
        return Documento.objects.filter(
            Q(tipo_de_documento__clase_documento__in=_SALDO_INICIAL_CLASES)
            | cls._filtro_documentos_saldo_inicial_inventario()
            | Q(id__in=dian_ids)
        )

    @classmethod
    def _qs_documentos_eliminables(cls) -> QuerySet:
        return Documento.objects.exclude(
            id__in=cls._qs_documentos_protegidos().values("id")
        )

    @classmethod
    def _qs_recibos_cxc_protegidos(cls) -> QuerySet:
        protegidos = cls._qs_documentos_protegidos().values("id")
        return ReciboCaja.objects.filter(
            facturas_pagadas__documento_id__in=protegidos
        ).distinct()

    @classmethod
    def _qs_recibos_cxc_eliminables(cls) -> QuerySet:
        return ReciboCaja.objects.exclude(
            id__in=cls._qs_recibos_cxc_protegidos().values("id")
        )

    @classmethod
    def _qs_egresos_cxp_protegidos(cls) -> QuerySet:
        protegidos = cls._qs_documentos_protegidos().values("id")
        return EgresoPago.objects.filter(
            obligaciones_pagadas__documento_id__in=protegidos
        ).distinct()

    @classmethod
    def _qs_egresos_cxp_eliminables(cls) -> QuerySet:
        return EgresoPago.objects.exclude(
            id__in=cls._qs_egresos_cxp_protegidos().values("id")
        )

    @classmethod
    def _qs_documentos_ct_protegidos(cls) -> QuerySet:
        ids_importacion = ImportacionSaldosContabilidadEjecucion.objects.exclude(
            documento_id__isnull=True
        ).values("documento_id")
        protegidos_inv = cls._qs_documentos_protegidos().values("id")
        recibos_prot = cls._qs_recibos_cxc_protegidos().values("id")
        egresos_prot = cls._qs_egresos_cxp_protegidos().values("id")
        return DocumentoCt.objects.filter(
            Q(tipo_comprobante__codigo=CODIGO_TIPO_COMPROBANTE_SALDOS_INICIALES)
            | Q(id__in=ids_importacion)
            | Q(documento_inv_origen_id__in=protegidos_inv)
            | Q(recibo_origen_id__in=recibos_prot)
            | Q(comp_egreso_origen_id__in=egresos_prot)
        ).distinct()

    @classmethod
    def _qs_documentos_ct_eliminables(cls) -> QuerySet:
        return DocumentoCt.objects.exclude(
            id__in=cls._qs_documentos_ct_protegidos().values("id")
        )

    @classmethod
    def _qs_eventos_cola(cls, empresa_id: int) -> QuerySet:
        return EventoCola.objects.filter(tenant_id=empresa_id)

    @classmethod
    def _construir_resumen(cls, empresa_id: int) -> "_ResumenPreview":
        dian = (
            cls._qs_documentos_protegidos()
            .filter(
                id__in=cls._qs_documentos_electronicos_protegidos().values(
                    "documento_id"
                )
            )
            .count()
        )
        saldo_inv = (
            cls._qs_documentos_protegidos()
            .filter(
                Q(tipo_de_documento__clase_documento__in=_SALDO_INICIAL_CLASES)
                | cls._filtro_documentos_saldo_inicial_inventario()
            )
            .count()
        )
        docs_inv = cls._qs_documentos_eliminables().count()
        ct_prot = cls._qs_documentos_ct_protegidos().count()
        ct_del = cls._qs_documentos_ct_eliminables().count()
        return _ResumenPreview(
            documentos_conservados_dian=dian,
            documentos_conservados_saldo_inicial=saldo_inv,
            documentos_contabilidad_conservados=ct_prot,
            documentos_inventario_eliminables=docs_inv,
            documentos_contabilidad_eliminables=ct_del,
            recibos_cxc=cls._qs_recibos_cxc_eliminables().count(),
            egresos_cxp=cls._qs_egresos_cxp_eliminables().count(),
            recibos_pos_ingreso=PosReciboIngreso.objects.count(),
            recibos_pos_egreso=PosReciboEgreso.objects.count(),
            dias_pos_control=PosControlDiario.objects.count(),
            eventos_cola=cls._qs_eventos_cola(empresa_id).count(),
        )

    @staticmethod
    def _snapshot_configuraciones_protegidas() -> Dict[str, Dict[str, Any]]:
        """
        Copia tarifa/manejo bolsa para restaurar al final de la limpieza.
        """
        snapshot: Dict[str, Dict[str, Any]] = {}
        for row in ConfiguracionGeneral.objects.filter(
            configuracion__in=_CONFIG_PROTEGIDA_LIMPIEZA
        ):
            snapshot[row.configuracion] = {
                "valor_texto": row.valor_texto,
                "valor_numero": row.valor_numero,
                "valor_booleano": row.valor_booleano,
            }
        return snapshot

    @staticmethod
    def _restaurar_configuraciones_protegidas(
        snapshot: Dict[str, Dict[str, Any]],
    ) -> None:
        for clave, defaults in snapshot.items():
            ConfiguracionGeneral.objects.update_or_create(
                configuracion=clave,
                defaults=defaults,
            )

    # ------------------------------------------------------------------ delete phases

    @classmethod
    def _eliminar_recibos_cxc(cls, contadores: LimpiezaContadores) -> None:
        protegidos = cls._qs_documentos_protegidos().values("id")
        recibos_protegidos = cls._qs_recibos_cxc_protegidos().values("id")

        n_det = ReciboFacturaPagada.objects.exclude(documento_id__in=protegidos).count()
        ReciboFacturaPagada.objects.exclude(documento_id__in=protegidos).delete()

        recibos_borrar = cls._qs_recibos_cxc_eliminables()
        n_ctas = ReciboCuentaBancaria.objects.filter(
            recibo_caja__in=recibos_borrar
        ).count()
        ReciboCuentaBancaria.objects.filter(recibo_caja__in=recibos_borrar).delete()
        n_rec = recibos_borrar.count()
        recibos_borrar.delete()
        contadores.recibos_cxc = n_rec
        logger.info(
            "Limpieza CxC: recibos=%s facturas_pagadas=%s cuentas=%s protegidos=%s",
            n_rec,
            n_det,
            n_ctas,
            ReciboCaja.objects.filter(id__in=recibos_protegidos).count(),
        )

    @classmethod
    def _eliminar_egresos_cxp(cls, contadores: LimpiezaContadores) -> None:
        protegidos = cls._qs_documentos_protegidos().values("id")

        n_obl = EgresoObligacionPagada.objects.exclude(
            documento_id__in=protegidos
        ).count()
        EgresoObligacionPagada.objects.exclude(documento_id__in=protegidos).delete()

        egresos_borrar = cls._qs_egresos_cxp_eliminables()
        n_ctas = EgresoCuentaBancaria.objects.filter(
            egreso_pago__in=egresos_borrar
        ).count()
        EgresoCuentaBancaria.objects.filter(egreso_pago__in=egresos_borrar).delete()
        n_eg = egresos_borrar.count()
        egresos_borrar.delete()
        contadores.egresos_cxp = n_eg
        logger.info(
            "Limpieza CxP: egresos=%s obligaciones=%s cuentas=%s",
            n_eg,
            n_obl,
            n_ctas,
        )

    @classmethod
    def _eliminar_recibos_pos(cls, contadores: LimpiezaContadores) -> None:
        n_ing = PosReciboIngreso.objects.count()
        n_egr = PosReciboEgreso.objects.count()
        PosReciboIngreso.objects.all().delete()
        PosReciboEgreso.objects.all().delete()
        contadores.recibos_pos_ingreso = n_ing
        contadores.recibos_pos_egreso = n_egr

    @classmethod
    def _eliminar_controles_diario_pos(cls, contadores: LimpiezaContadores) -> None:
        n = PosControlDiario.objects.count()
        if n:
            PosControlDiario.objects.all().delete()
        contadores.dias_pos_control = n
        logger.info("Limpieza POS: controles_diario=%s", n)

    @classmethod
    def _eliminar_documentos_contabilidad(cls, contadores: LimpiezaContadores) -> None:
        qs = cls._qs_documentos_ct_eliminables()
        n = qs.count()
        if n:
            qs.delete()
        contadores.documentos_contabilidad = n

    @classmethod
    def _eliminar_eventos_cola(
        cls, contadores: LimpiezaContadores, empresa_id: int
    ) -> None:
        qs = cls._qs_eventos_cola(empresa_id)
        n = qs.count()
        if n:
            qs.delete()
        contadores.eventos_cola = n

    @classmethod
    def _ordenar_ids_documentos_para_borrado(
        cls, documentos: List[tuple[int, int | None]]
    ) -> List[int]:
        """
        Notas / hijos (con factura_origen) antes que el documento origen.
        """
        return [
            doc_id
            for doc_id, _ in sorted(
                documentos,
                key=lambda row: (
                    0 if row[1] else 1,
                    -int(row[0] or 0),
                ),
            )
        ]

    @classmethod
    def _eliminar_documentos_inventario(cls, contadores: LimpiezaContadores) -> None:
        documentos = list(
            cls._qs_documentos_eliminables().values_list("id", "factura_origen_id")
        )
        for documento_id in cls._ordenar_ids_documentos_para_borrado(documentos):
            DocumentoService.delete_documento_en_limpieza(documento_id)
            contadores.documentos_inventario += 1

    @classmethod
    def _limpiar_tablas_saldo_inventario(
        cls, contadores: LimpiezaContadores, empresa_id: int
    ) -> None:
        resultado = LimpiarSaldosInventarioTrasMovimientosService.ejecutar_y_organizar(
            empresa_id
        )
        contadores.saldos_producto_inventario = resultado.saldos_producto
        contadores.saldos_producto_log_inventario = resultado.saldos_producto_log
        contadores.tmp_saldos_verificacion = resultado.tmp_saldos_verificacion
        logger.info(
            "Limpieza saldos inventario: producto=%s log=%s tmp=%s",
            resultado.saldos_producto,
            resultado.saldos_producto_log,
            resultado.tmp_saldos_verificacion,
        )


@dataclass  # pylint: disable=too-many-instance-attributes
class _ResumenPreview:
    documentos_conservados_dian: int
    documentos_conservados_saldo_inicial: int
    documentos_contabilidad_conservados: int
    documentos_inventario_eliminables: int
    documentos_contabilidad_eliminables: int
    recibos_cxc: int
    egresos_cxp: int
    recibos_pos_ingreso: int
    recibos_pos_egreso: int
    dias_pos_control: int
    eventos_cola: int

    def total_eliminables(self) -> int:
        return (
            self.documentos_inventario_eliminables
            + self.documentos_contabilidad_eliminables
            + self.recibos_cxc
            + self.egresos_cxp
            + self.recibos_pos_ingreso
            + self.recibos_pos_egreso
            + self.dias_pos_control
            + self.eventos_cola
        )

    def as_preview(self) -> Dict[str, Any]:
        return {
            "eliminables": {
                "documentos_inventario": self.documentos_inventario_eliminables,
                "documentos_contabilidad": self.documentos_contabilidad_eliminables,
                "recibos_cxc": self.recibos_cxc,
                "egresos_cxp": self.egresos_cxp,
                "recibos_pos_ingreso": self.recibos_pos_ingreso,
                "recibos_pos_egreso": self.recibos_pos_egreso,
                "dias_pos_control": self.dias_pos_control,
                "eventos_cola": self.eventos_cola,
                "total": self.total_eliminables(),
            },
            "conservados": {
                "documentos_dian_enviados": self.documentos_conservados_dian,
                "documentos_saldo_inicial": self.documentos_conservados_saldo_inicial,
                "documentos_contabilidad_saldos_iniciales": (
                    self.documentos_contabilidad_conservados
                ),
            },
        }


class _TenantDbContext:
    def __init__(self, empresa_id: int):
        self.empresa_id = int(empresa_id)
        self.db_alias: str | None = None

    def __enter__(self):
        LimpiarMovimientosEmpresaService._validar_empresa_existe(self.empresa_id)
        try:
            self.db_alias = CompanyDbResolver.resolve_company_db(self.empresa_id)
        except ValueError as exc:
            LimpiarMovimientosEmpresaService._mapear_error_resolver(exc)
        except Exception as exc:
            logger.warning(
                "Limpieza: BD no disponible empresa_id=%s: %s", self.empresa_id, exc
            )
            raise LimpiarMovimientosBdNoDisponibleError() from exc
        set_current_db_name(self.db_alias)
        return self

    def __exit__(self, exc_type, exc, tb):
        clear_current_db_name()
        return False
