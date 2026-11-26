"""
Servicios — generación (ejecución) de cierres contables.
"""

from __future__ import annotations

import logging
import threading
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import close_old_connections, transaction
from django.db.models import DecimalField, ExpressionWrapper, F
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.common.errors.errores_periodo import PeriodoCreateError
from ewoa.common.models.periodo import Periodo
from ewoa.common.services.periodo_services import MES_CIERRE_CONTABLE, PeriodoService
from ewoa.contabilidad.errors.errores_cierre_contable import (
    CierreContableDatoRequeridoError,
    CierreContableDatosInvalidosError,
    CierreContableGeneracionEnCursoError,
    CierreContableGeneracionNoEncontradaError,
    CierreContableGeneracionYaCompletadaError,
    CierreContableNoEncontradoError,
    CierreContablePermissionError,
    CierreContableSinSaldosPorCerrarError,
    CierreContableTipoComprobanteNoDefinidoError,
    CierreContableTipoComprobanteNoPermitidoError,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtItemCuentaRequiereCentroCostoError,
    DocumentoCtItemCuentaRequiereNitError,
    DocumentoCtNoEncontradoError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.cierre_contable import CierreContable
from ewoa.contabilidad.models.cierre_contable_generacion import (
    CierreContableGeneracion,
    CierreContableGeneracionEstado,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.serializers.cierre_contable_generacion import (
    CierreContableGeneracionSerializer,
)
from ewoa.contabilidad.services.cierre_contable_service import _cargar_con_relaciones
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.services.documento_ct_service import (
    DocumentoCtService,
    recalcular_totales_documento,
)
from ewoa.contabilidad.utils.puc_cuenta import ids_detalle_para_saldos
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.tenant_transaction import atomic_tenant, resolve_tenant_db_alias

User = get_user_model()
logger = logging.getLogger(__name__)


PERMISO_GENERAR = "contabilidad.generate_cierrecontable"


def _validar_permiso_generar(user) -> None:
    if user is None or not user.has_perm(PERMISO_GENERAR):
        raise CierreContablePermissionError(action="realizar cierre contable")


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise CierreContableDatoRequeridoError(field=campo)


def _parse_anio(valor: Any) -> int:
    if isinstance(valor, bool):
        raise CierreContableDatosInvalidosError(
            _("El año no es válido."),
            field="anio",
        )
    try:
        anio = int(valor)
    except (TypeError, ValueError) as exc:
        raise CierreContableDatosInvalidosError(
            _("El año no es válido."),
            field="anio",
        ) from exc
    if not (2000 <= anio <= 2999):
        raise CierreContableDatosInvalidosError(
            _("El año no es válido."),
            field="anio",
        )
    return anio


def _parse_cierre_contable_id(valor: Any) -> int:
    try:
        return int(valor)
    except (TypeError, ValueError) as exc:
        raise CierreContableDatoRequeridoError(field="cierre_contable") from exc


def _asegurar_periodo_cierre(anio: int) -> None:
    if Periodo.objects.filter(anio=anio, mes=MES_CIERRE_CONTABLE).exists():
        return
    if not Periodo.objects.filter(anio=anio, mes=12).exists():
        raise PeriodoCreateError(
            mensaje="No existe el período 12 requerido para el cierre contable.",
            solucion="Cree el período 12 antes de generar el cierre contable.",
            campo="periodo",
        )
    PeriodoService._crear_periodo_cierre(anio)


def _resolver_tipo_comprobante(cierre: CierreContable) -> TipoComprobante:
    if cierre.tipo_comprobante_id:
        tipo = cierre.tipo_comprobante
        if tipo is None:
            raise TipoComprobanteNoEncontradoError()
        if not tipo.activo:
            raise TipoComprobanteInactivoError()
        if tipo.clase_documento != ClaseDocumentoComprobanteChoices.CIERRE_ANIO:
            raise CierreContableTipoComprobanteNoPermitidoError()
        return tipo

    tipos = list(
        TipoComprobante.objects.filter(
            clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
            activo=True,
        ).order_by("codigo")
    )
    if len(tipos) != 1:
        raise CierreContableTipoComprobanteNoDefinidoError()
    return tipos[0]


def _resolver_prefijo_bodega(tipo: TipoComprobante) -> str:
    consecutivo = (
        TipoComprobanteConsecutivo.objects.filter(tipo_comprobante=tipo)
        .select_related("bodega")
        .order_by("bodega_id")
        .first()
    )
    if consecutivo is None:
        raise CierreContableDatosInvalidosError(
            "No hay consecutivo de tipo comprobante configurado para el cierre.",
            field="tipo_comprobante_cierre",
        )
    return consecutivo.bodega.prefijo


def _validar_tercero_cuenta(cuenta, tercero_id: int | None) -> None:
    if cuenta.requiere_nit and tercero_id is None:
        raise DocumentoCtItemCuentaRequiereNitError()


def _validar_centro_cuenta(cuenta, centro_id: int | None) -> None:
    if cuenta.requiere_centro_costo and centro_id is None:
        raise DocumentoCtItemCuentaRequiereCentroCostoError()


def _resolver_tercero_contrapartida(
    cierre: CierreContable, saldo: SaldoContable
) -> int | None:
    if cierre.tercero_de_cierre_id is not None:
        return cierre.tercero_de_cierre_id
    return saldo.tercero_id


def _resolver_centro_contrapartida(
    cierre: CierreContable,
    saldo: SaldoContable,
) -> int | None:
    if cierre.centro_costo_de_cierre_id is not None:
        return cierre.centro_costo_de_cierre_id
    return saldo.centro_costo_id


from ewoa.contabilidad.utils.naturaleza_contable import naturaleza_opuesta


def _debito_credito_cierre_saldo(saldo_final: Decimal) -> str:
    if saldo_final > 0:
        return DebitoCreditoChoices.CREDITO
    return DebitoCreditoChoices.DEBITO


def _debito_credito_opuesto(debito_credito: str) -> str:
    return naturaleza_opuesta(debito_credito)


def _crear_item_documento(
    user,
    *,
    documento_id: int,
    cuenta_id: int,
    tercero_id: int | None,
    centro_id: int | None,
    valor: Decimal,
    debito_credito: str,
    observaciones: str = "",
) -> None:
    DocumentoCtItemService.adicionar(
        user,
        {
            "documento": documento_id,
            "cuenta_contable": cuenta_id,
            "tercero": tercero_id,
            "centro_costo": centro_id,
            "valor_movimiento": valor,
            "debito_credito": debito_credito,
            "observaciones": observaciones,
        },
        registrar_ajuste_manual=False,
    )


def _obtener_saldos_a_cerrar(cierre: CierreContable, anio: int):
    cuenta_ids = tuple(
        cierre.cuentas_cerrar.values_list("cuenta_contable_cerrar_id", flat=True)
    )
    if not cuenta_ids:
        return SaldoContable.objects.none()

    ids_detalle = ids_detalle_para_saldos(cuenta_ids)
    if not ids_detalle:
        return SaldoContable.objects.none()

    saldo_final = ExpressionWrapper(
        F("saldo_anterior") + F("total_debitos") - F("total_creditos"),
        output_field=DecimalField(max_digits=21, decimal_places=6),
    )
    return (
        SaldoContable.objects.filter(
            anio=anio,
            mes=MES_CIERRE_CONTABLE,
            cuenta_contable_id__in=ids_detalle,
        )
        .annotate(saldo_final_calc=saldo_final)
        .exclude(saldo_final_calc=0)
        .select_related("cuenta_contable", "tercero", "centro_costo")
        .order_by(
            "cuenta_contable__cuenta_contable",
            "tercero_id",
            "centro_costo_id",
        )
    )


def _requiere_contrapartida_por_saldo(cierre: CierreContable) -> bool:
    return (
        cierre.tercero_de_cierre_id is None or cierre.centro_costo_de_cierre_id is None
    )


def _crear_ajuste_contrapartida_global(
    user,
    *,
    documento_id: int,
    cierre: CierreContable,
) -> None:
    # recalcular_totales_documento actualiza cabecera y no retorna instancia
    recalcular_totales_documento(documento_id)
    documento = (
        DocumentoCt.objects.filter(pk=documento_id)
        .only("id", "total_debitos", "total_creditos")
        .first()
    )
    if documento is None:
        raise DocumentoCtNoEncontradoError()
    diferencia = (documento.total_debitos or Decimal("0")) - (
        documento.total_creditos or Decimal("0")
    )
    if diferencia == 0:
        return

    cuenta = cierre.cuenta_de_cierre
    tercero_id = cierre.tercero_de_cierre_id
    centro_id = cierre.centro_costo_de_cierre_id
    _validar_tercero_cuenta(cuenta, tercero_id)
    _validar_centro_cuenta(cuenta, centro_id)

    valor = abs(diferencia)
    debito_credito = (
        DebitoCreditoChoices.CREDITO if diferencia > 0 else DebitoCreditoChoices.DEBITO
    )
    _crear_item_documento(
        user,
        documento_id=documento_id,
        cuenta_id=cuenta.id,
        tercero_id=tercero_id,
        centro_id=centro_id,
        valor=valor,
        debito_credito=debito_credito,
        observaciones=f"(c) {cierre.descripcion}",
    )


def _obtener_generacion(tarea_id: int) -> CierreContableGeneracion:
    tarea = (
        CierreContableGeneracion.objects.select_related(
            "cierre_contable",
            "documento_ct__tipo_comprobante",
        )
        .filter(pk=tarea_id)
        .first()
    )
    if tarea is None:
        raise CierreContableGeneracionNoEncontradaError()
    return tarea


def _serializar_tarea(tarea: CierreContableGeneracion) -> dict:
    return CierreContableGeneracionSerializer(tarea).data


def _marcar_error(tarea: CierreContableGeneracion, error: Exception) -> None:
    codigo = ""
    mensaje = str(error)
    if isinstance(error, ContabilidadError):
        errores = error.detail.get("errors", [])
        if errores:
            codigo = errores[0].get("code", "")
            mensaje = errores[0].get("message", mensaje)
    elif hasattr(error, "detail") and isinstance(error.detail, dict):
        errores = error.detail.get("errors", [])
        if errores:
            codigo = errores[0].get("code", "")
            mensaje = errores[0].get("message", mensaje)

    tarea.estado = CierreContableGeneracionEstado.ERROR
    tarea.error_codigo = codigo
    tarea.error_mensaje = mensaje
    tarea.procesado_at = timezone.now()
    tarea.save(
        update_fields=[
            "estado",
            "error_codigo",
            "error_mensaje",
            "procesado_at",
            "updated_at",
        ]
    )


def _validar_generacion_permitida(cierre_id: int, anio: int) -> None:
    tarea_existente = (
        CierreContableGeneracion.objects.filter(
            cierre_contable_id=cierre_id,
            anio=anio,
        )
        .order_by("-created_at", "-id")
        .first()
    )
    if tarea_existente is None:
        return

    if tarea_existente.estado == CierreContableGeneracionEstado.COMPLETADO:
        raise CierreContableGeneracionYaCompletadaError(anio=anio)

    if tarea_existente.estado in (
        CierreContableGeneracionEstado.PENDIENTE,
        CierreContableGeneracionEstado.EN_EJECUCION,
    ):
        raise CierreContableGeneracionEnCursoError()


def _programar_ejecucion(tarea_id: int, user_id: int, db_alias: str) -> None:
    # En producción se ejecuta en hilo tras commit del tenant. Migración futura a cola
    # persistente (Celery/RQ) para reintentos y supervivencia a reinicios del worker.
    if getattr(settings, "TESTING", False):
        user = User.objects.get(pk=user_id)
        try:
            CierreContableGeneracionService.ejecutar_tarea(
                tarea_id=tarea_id,
                user=user,
            )
        except Exception:
            # El resultado (incluido el error) queda persistido en la tarea;
            # el lanzamiento siempre responde 202 igual que en modo asíncrono.
            logger.exception("Error ejecutando generación cierre contable %s", tarea_id)
        return

    def _run() -> None:
        set_current_db_name(db_alias)
        try:
            close_old_connections()
            user = User.objects.using(db_alias).get(pk=user_id)
            CierreContableGeneracionService.ejecutar_tarea(
                tarea_id=tarea_id,
                user=user,
            )
        except Exception:
            logger.exception("Error ejecutando generación cierre contable %s", tarea_id)
        finally:
            clear_current_db_name()
            close_old_connections()

    transaction.on_commit(
        lambda: threading.Thread(target=_run, daemon=True).start(),
        using=db_alias,
    )


class CierreContableGeneracionService:
    @staticmethod
    @atomic_tenant
    def lanzar_generacion(
        user,
        cierre_id: int,
        payload: dict,
    ) -> dict:
        _validar_permiso_generar(user)

        _campo_requerido(payload, "anio")
        _campo_requerido(payload, "cierre_contable")

        anio = _parse_anio(payload["anio"])
        cierre_contable_id = _parse_cierre_contable_id(payload["cierre_contable"])
        if cierre_contable_id != int(cierre_id):
            raise CierreContableDatosInvalidosError(
                "El cierre contable del cuerpo no coincide con la URL.",
                field="cierre_contable",
            )

        cierre = CierreContable.objects.select_for_update().filter(pk=cierre_id).first()
        if cierre is None:
            raise CierreContableNoEncontradoError()
        cierre = _cargar_con_relaciones(cierre.pk)
        if not cierre.activo:
            raise CierreContableDatosInvalidosError(
                "El cierre contable no está activo.",
                field="cierre_contable",
            )

        _asegurar_periodo_cierre(anio)
        _resolver_tipo_comprobante(cierre)
        _validar_generacion_permitida(cierre_id, anio)

        tarea = CierreContableGeneracion.objects.create(
            cierre_contable=cierre,
            anio=anio,
            usuario=user,
            estado=CierreContableGeneracionEstado.PENDIENTE,
        )

        db_alias = resolve_tenant_db_alias(user)
        _programar_ejecucion(tarea.id, user.id, db_alias)
        tarea.refresh_from_db()

        return {
            "message": "Generación de cierre contable iniciada",
            "data": _serializar_tarea(tarea),
        }

    @staticmethod
    def consultar_estado(user, tarea_id: int, *, cierre_id: int | None = None) -> dict:
        _validar_permiso_generar(user)
        tarea = _obtener_generacion(tarea_id)
        if cierre_id is not None and tarea.cierre_contable_id != int(cierre_id):
            raise CierreContableGeneracionNoEncontradaError()
        return {
            "message": "Estado generación cierre contable",
            "data": _serializar_tarea(tarea),
        }

    @staticmethod
    def ejecutar_tarea(*, tarea_id: int, user) -> None:
        db_alias = resolve_tenant_db_alias(user)

        tarea = CierreContableGeneracion.objects.get(pk=tarea_id)
        if tarea.estado not in (
            CierreContableGeneracionEstado.PENDIENTE,
            CierreContableGeneracionEstado.ERROR,
        ):
            return

        tarea.estado = CierreContableGeneracionEstado.EN_EJECUCION
        tarea.error_codigo = ""
        tarea.error_mensaje = ""
        tarea.save(
            update_fields=["estado", "error_codigo", "error_mensaje", "updated_at"]
        )

        try:
            documento = CierreContableGeneracionService._procesar_cierre_atomico(
                tarea_id=tarea_id,
                user=user,
                db_alias=db_alias,
            )
        except Exception as error:
            # El procesamiento se revirtió en su propio savepoint;
            # el estado ERROR se persiste fuera de esa transacción.
            _marcar_error(tarea, error)
            raise

        tarea.documento_ct = documento
        tarea.estado = CierreContableGeneracionEstado.COMPLETADO
        tarea.procesado_at = timezone.now()
        tarea.save(
            update_fields=[
                "documento_ct",
                "estado",
                "procesado_at",
                "updated_at",
            ]
        )

    @staticmethod
    def _procesar_cierre_atomico(*, tarea_id: int, user, db_alias: str):
        with transaction.atomic(using=db_alias):
            tarea = (
                CierreContableGeneracion.objects.select_for_update(of=("self",))
                .select_related(
                    "cierre_contable__cuenta_de_cierre",
                    "cierre_contable__tipo_comprobante",
                )
                .prefetch_related(
                    "cierre_contable__cuentas_cerrar__cuenta_contable_cerrar",
                )
                .get(pk=tarea_id)
            )
            return CierreContableGeneracionService._procesar_cierre(
                user=user,
                cierre=tarea.cierre_contable,
                anio=tarea.anio,
            )

    @staticmethod
    def _procesar_cierre(user, *, cierre: CierreContable, anio: int):
        _asegurar_periodo_cierre(anio)
        tipo = _resolver_tipo_comprobante(cierre)
        prefijo = _resolver_prefijo_bodega(tipo)

        saldos = list(_obtener_saldos_a_cerrar(cierre, anio))
        if not saldos:
            raise CierreContableSinSaldosPorCerrarError(anio=anio)

        documento = DocumentoCtService.adicionar(
            user,
            {
                "tipo_comprobante": tipo.id,
                "prefijo": prefijo,
                "anio": anio,
                "mes": MES_CIERRE_CONTABLE,
                "dia": 31,
                "observaciones": cierre.descripcion,
            },
        )

        contrapartida_por_saldo = _requiere_contrapartida_por_saldo(cierre)
        hubo_contrapartidas = False

        for saldo in saldos:
            saldo_final = saldo.saldo_final_calc
            valor = abs(saldo_final)
            dc_saldo = _debito_credito_cierre_saldo(saldo_final)

            _validar_tercero_cuenta(saldo.cuenta_contable, saldo.tercero_id)
            _validar_centro_cuenta(saldo.cuenta_contable, saldo.centro_costo_id)

            _crear_item_documento(
                user,
                documento_id=documento.id,
                cuenta_id=saldo.cuenta_contable_id,
                tercero_id=saldo.tercero_id,
                centro_id=saldo.centro_costo_id,
                valor=valor,
                debito_credito=dc_saldo,
            )

            if contrapartida_por_saldo:
                tercero_cp = _resolver_tercero_contrapartida(cierre, saldo)
                centro_cp = _resolver_centro_contrapartida(cierre, saldo)
                cuenta_cp = cierre.cuenta_de_cierre
                _validar_tercero_cuenta(cuenta_cp, tercero_cp)
                _validar_centro_cuenta(cuenta_cp, centro_cp)
                _crear_item_documento(
                    user,
                    documento_id=documento.id,
                    cuenta_id=cuenta_cp.id,
                    tercero_id=tercero_cp,
                    centro_id=centro_cp,
                    valor=valor,
                    debito_credito=_debito_credito_opuesto(dc_saldo),
                )
                hubo_contrapartidas = True

        if not hubo_contrapartidas:
            _crear_ajuste_contrapartida_global(
                user,
                documento_id=documento.id,
                cierre=cierre,
            )

        recalcular_totales_documento(documento.id)
        return DocumentoCtService.cerrar_edicion(user, documento.id)
