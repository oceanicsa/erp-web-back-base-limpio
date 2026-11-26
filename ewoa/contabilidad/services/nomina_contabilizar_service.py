"""
Vista previa y encolado de contabilización de nómina.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils.translation import gettext as _

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    EN_PROCESO,
    INTERFAZADO,
    PENDIENTE_CONTABILIDAD,
    SIN_INTERFAZAR,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_NOMINA,
    payload_usuario_disparador,
    stream_contabilidad,
)
from ewoa.contabilidad.errors.errores_nomina_regla_contable import (
    NominaContabilizarEntradaInvalidaError,
    NominaContabilizarEstadoError,
    NominaContabilizarFechaError,
    NominaContabilizarPendienteError,
    NominaReglaContablePermissionError,
)
from ewoa.contabilidad.services.motor_reglas_contables.nomina_reglas import (
    MotorReglasNomina,
)
from ewoa.contabilidad.services.nomina_regla_contable_service import (
    NominaReglaContableService,
)
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.core.tenant_transaction import ensure_tenant_db_connection
from ewoa.core.utils.plan_modulo import (
    _resolver_empresa_id,
    empresa_tiene_modulo_contabilidad_para_usuario,
)
from ewoa.nomina.models.liquidacion import EstadoNominaChoices, NominaEncabezado


def _serializar_linea(ln) -> dict[str, Any]:
    return {
        "bloque": ln.bloque,
        "centro_costo_id": ln.centro_costo_id,
        "codigo_concepto": ln.codigo_concepto,
        "cuenta_contable_id": ln.cuenta_contable_id,
        "naturaleza": ln.naturaleza,
        "valor": str(ln.valor),
        "tercero_id": ln.tercero_id,
        "empleado_id": ln.empleado_id,
        "descripcion": ln.descripcion,
        "detalle_id": ln.detalle_id,
    }


class NominaContabilizarService:
    @staticmethod
    def parse_encabezado_ids(raw: object) -> list[int]:
        if not isinstance(raw, list):
            raise NominaContabilizarEntradaInvalidaError(
                "encabezado_ids",
                _("«encabezado_ids» debe ser una lista de IDs."),
            )
        ids: list[int] = []
        for item in raw:
            try:
                ids.append(int(item))
            except (TypeError, ValueError) as exc:
                raise NominaContabilizarEntradaInvalidaError(
                    "encabezado_ids",
                    _("ID de nómina inválido: %(valor)s") % {"valor": item},
                ) from exc
        return ids

    @staticmethod
    def parse_fecha_contable(raw: object, *, requerida: bool) -> date | None:
        if not raw:
            if requerida:
                raise NominaContabilizarFechaError()
            return None
        try:
            return date.fromisoformat(str(raw)[:10])
        except ValueError as exc:
            raise NominaContabilizarEntradaInvalidaError(
                "fecha_contable",
                _("Fecha contable inválida."),
            ) from exc

    @classmethod
    def validar_modulo(cls, user: AbstractUser) -> None:
        if not empresa_tiene_modulo_contabilidad_para_usuario(user):
            raise NominaReglaContablePermissionError("contabilizar")

    @classmethod
    def listar_candidatas(cls) -> list[dict[str, Any]]:
        filtro_liq = Q(detalles__estado=EstadoNominaChoices.LIQUIDADA)
        qs = (
            NominaEncabezado.objects.filter(estado=EstadoNominaChoices.LIQUIDADA)
            .exclude(estado_interfaz_contabilidad=INTERFAZADO)
            .annotate(
                empleados=Count("detalles", filter=filtro_liq),
                neto_total=Sum("detalles__neto", filter=filtro_liq),
            )
            .order_by("-fecha_fin", "-id")
        )
        out = []
        for enc in qs:
            neto = enc.neto_total or 0
            out.append(
                {
                    "id": enc.pk,
                    "nombre": enc.nombre or str(enc),
                    "fecha_fin": enc.fecha_fin.isoformat(),
                    "empleados": enc.empleados,
                    "neto_total": str(neto),
                    "estado_interfaz_contabilidad": (enc.estado_interfaz_contabilidad),
                }
            )
        return out

    @classmethod
    def preview(
        cls,
        user: AbstractUser,
        *,
        encabezado_ids: list[int],
        fecha_contable: date | None,
    ) -> dict[str, Any]:
        NominaReglaContableService.validar_permiso_ver(user)
        cls.validar_modulo(user)
        documentos = []
        for enc_id in encabezado_ids:
            enc = NominaEncabezado.objects.filter(pk=enc_id).first()
            if enc is None:
                raise NominaContabilizarEstadoError(
                    _("Nómina %(id)s no encontrada.") % {"id": enc_id}
                )
            if enc.estado != EstadoNominaChoices.LIQUIDADA:
                raise NominaContabilizarEstadoError(
                    _("La nómina %(id)s no está liquidada.") % {"id": enc_id}
                )
            motor = MotorReglasNomina.generar(enc)
            documentos.append(
                {
                    "encabezado_id": enc.pk,
                    "nombre": enc.nombre or str(enc),
                    "fecha_contable": (
                        fecha_contable.isoformat() if fecha_contable else None
                    ),
                    "bloques": {
                        bloque: [_serializar_linea(ln) for ln in lineas]
                        for bloque, lineas in motor.bloques.items()
                    },
                    "totales_debito": {
                        k: str(v) for k, v in motor.totales_debito.items()
                    },
                    "totales_credito": {
                        k: str(v) for k, v in motor.totales_credito.items()
                    },
                    "diferencia": {k: str(v) for k, v in motor.diferencia.items()},
                    "pendientes": motor.pendientes,
                    "cuadra": all(v == 0 for v in motor.diferencia.values())
                    and not motor.pendientes,
                }
            )
        return {"documentos": documentos}

    @classmethod
    def encolar(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        *,
        encabezado_ids: list[int],
        fecha_contable: date,
    ) -> dict[str, Any]:
        NominaReglaContableService.validar_permiso_cambio(user)
        cls.validar_modulo(user)
        preview = cls.preview(
            user, encabezado_ids=encabezado_ids, fecha_contable=fecha_contable
        )
        for doc in preview["documentos"]:
            if not doc["cuadra"]:
                if doc["pendientes"]:
                    raise NominaContabilizarPendienteError(
                        pendientes=len(doc["pendientes"])
                    )
                raise NominaContabilizarEstadoError(
                    _("El asiento propuesto no cuadra.")
                )
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise NominaReglaContablePermissionError("contabilizar")
        tenant_id = int(empresa_id)
        encolados = []
        omitidos: list[dict[str, Any]] = []
        db_alias = ensure_tenant_db_connection(user)
        with transaction.atomic(using=db_alias):
            for enc_id in encabezado_ids:
                enc = NominaEncabezado.objects.select_for_update().get(pk=enc_id)
                if enc.estado_interfaz_contabilidad == INTERFAZADO:
                    omitidos.append(
                        {
                            "encabezado_id": enc_id,
                            "motivo": "ya_interfazado",
                        }
                    )
                    continue
                enc.estado_interfaz_contabilidad = EN_PROCESO
                enc.save(update_fields=["estado_interfaz_contabilidad"])
                corr = f"nomina-{enc_id}"
                payload = {
                    "origen": ORIGEN_NOMINA,
                    "documento_id": enc_id,
                    "fecha_contable": fecha_contable.isoformat(),
                    **payload_usuario_disparador(user),
                }
                envelope = EventEnvelope(
                    tenant_id=tenant_id,
                    event_type=EVENT_CONTABILIZAR_DOCUMENTO,
                    correlation_id=corr,
                    payload=payload,
                )
                evento = EventOutboxService.registrar_y_publicar_on_commit(
                    stream_contabilidad(),
                    envelope,
                    dominio=DOMINIO_CONTABILIDAD,
                    origen=ORIGEN_NOMINA,
                    referencia_id=enc_id,
                )
                encolados.append(
                    {
                        "encabezado_id": enc_id,
                        "correlation_id": corr,
                        "evento_cola_id": evento.pk if evento else None,
                    }
                )
        return {
            "encolados": encolados,
            "omitidos": omitidos,
            "preview": preview,
        }

    @classmethod
    def marcar_pendiente_parametrizacion(cls, encabezado_id: int) -> None:
        NominaEncabezado.objects.filter(pk=encabezado_id).update(
            estado_interfaz_contabilidad=PENDIENTE_CONTABILIDAD
        )

    @classmethod
    def marcar_sin_contabilizar(cls, encabezado_id: int) -> None:
        NominaEncabezado.objects.filter(pk=encabezado_id).update(
            estado_interfaz_contabilidad=SIN_INTERFAZAR
        )
