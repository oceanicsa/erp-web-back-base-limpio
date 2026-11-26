"""Contabilización / reversión manual de recibos POS (ingreso y egreso)."""

from __future__ import annotations

from typing import Any, Type

from django.db import transaction

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
    INTERFAZADO,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    EVENT_REVERTIR_CONTABILIDAD,
    MOMENTO_MANUAL,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
    payload_usuario_disparador,
    stream_contabilidad,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
    _mensaje_excepcion,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.core.utils.plan_modulo import (
    _resolver_empresa_id,
    empresa_tiene_modulo_contabilidad_para_usuario,
)
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices,
    PosReciboEgreso,
    PosReciboIngreso,
)
from ewoa.pos.serializers.recibo_egreso import PosReciboEgresoReadSerializer
from ewoa.pos.serializers.recibo_ingreso import PosReciboIngresoReadSerializer
from ewoa.pos.utils.interfaz_contabilidad import pos_recibo_contabiliza

_INGRESO = TIPO_RECIBO_POS_INGRESO
_EGRESO = TIPO_RECIBO_POS_EGRESO


def _modulo_activo(user) -> bool:
    return empresa_tiene_modulo_contabilidad_para_usuario(user)


def _documento_ct_vigente(recibo, tipo_recibo: str) -> DocumentoCt | None:
    if tipo_recibo == _INGRESO:
        return (
            DocumentoCt.objects.filter(
                pos_recibo_ingreso_origen_id=recibo.pk,
                anulado=False,
            )
            .only("pk")
            .first()
        )
    return (
        DocumentoCt.objects.filter(
            pos_recibo_egreso_origen_id=recibo.pk,
            anulado=False,
        )
        .only("pk")
        .first()
    )


class ContabilizarPosReciboManualService:
    @classmethod
    def ejecutar_ingreso(cls, user, recibo_id: int) -> dict[str, Any]:
        return cls._ejecutar(
            user,
            recibo_id,
            PosReciboIngreso,
            PosReciboIngresoReadSerializer,
            _INGRESO,
        )

    @classmethod
    def ejecutar_egreso(cls, user, recibo_id: int) -> dict[str, Any]:
        return cls._ejecutar(
            user,
            recibo_id,
            PosReciboEgreso,
            PosReciboEgresoReadSerializer,
            _EGRESO,
        )

    @classmethod
    def _ejecutar(
        cls,
        user,
        recibo_id: int,
        model: Type[PosReciboIngreso] | Type[PosReciboEgreso],
        serializer_class,
        tipo_recibo: str,
    ) -> dict[str, Any]:
        error_regla: Exception | None = None
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo resolver la empresa del usuario.",
                code="CTB_POS_MANUAL_EMPRESA",
            )
        envelope: EventEnvelope | None = None
        evento: EventoCola | None = None
        with transaction.atomic(using=db_alias):
            recibo = cls._bloquear(model, recibo_id)
            cls._validar_contabilizar(user, recibo)
            existente = _documento_ct_vigente(recibo, tipo_recibo)
            if existente is not None:
                model.objects.filter(pk=recibo.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.INTERFAZADO
                    ),
                )
                recibo.refresh_from_db()
                return cls._respuesta_contabilizar(
                    recibo,
                    serializer_class,
                    existente.pk,
                    idempotente=True,
                )

            envelope, evento = cls._preparar_evento(
                user,
                recibo,
                int(empresa_id),
                tipo_recibo,
            )
            cls._marcar_en_proceso(model, recibo.pk)
            EventOutboxService.marcar_procesando(evento.pk)
            try:
                with transaction.atomic(using=db_alias):
                    resultado = ContabilizarDocumentoService._procesar_pos(
                        envelope,
                        evento,
                    )
            except (
                ContabilizarDocumentoError,
                PeriodoClosedError,
                PeriodoNotFoundError,
                ContabilidadError,
            ) as exc:
                model.objects.filter(pk=recibo.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
                    ),
                )
                EventOutboxService.marcar_error(
                    evento.pk,
                    _mensaje_excepcion(exc)[1],
                )
                error_regla = exc
            else:
                EventOutboxService.marcar_completado(evento.pk)
                if envelope is not None:
                    ContabilizarDocumentoService._notificar_exito_si_aplica(
                        envelope,
                        resultado,
                        db_alias,
                    )
                recibo.refresh_from_db()
                return cls._respuesta_contabilizar(
                    recibo,
                    serializer_class,
                    int(resultado.get("documento_ct_id") or 0),
                    idempotente=bool(resultado.get("idempotente")),
                    evento_cola_id=evento.pk,
                )

        if error_regla is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo contabilizar el recibo POS.",
            )
        code, mensaje = _mensaje_excepcion(error_regla)
        raise ContabilizarDocumentoManualError(
            mensaje,
            status_code=400,
            code=code,
        )

    @staticmethod
    def _bloquear(model, recibo_id: int):
        recibo = (
            model.objects.select_for_update(of=("self",))
            .select_related("bodega", "tercero", "forma_de_pago")
            .filter(pk=recibo_id)
            .first()
        )
        if recibo is None:
            raise ContabilizarDocumentoManualError(
                "No se encontró el recibo.",
                status_code=404,
                code="CTB_POS_MANUAL_404",
            )
        return recibo

    @staticmethod
    def _validar_contabilizar(user, recibo) -> None:
        if recibo.anulado:
            raise ContabilizarDocumentoManualError(
                "El recibo está anulado.",
                code="CTB_POS_MANUAL_ANULADO",
            )
        if not pos_recibo_contabiliza(recibo):
            raise ContabilizarDocumentoManualError(
                "El recibo no tiene movimiento contabilizable.",
                code="CTB_POS_MANUAL_DETALLE",
            )
        if not _modulo_activo(user):
            raise ContabilizarDocumentoManualError(
                "La empresa no tiene el módulo de contabilidad.",
                code="CTB_POS_MANUAL_MODULO",
            )

    @staticmethod
    def _correlation_id_manual(recibo, tipo_recibo: str) -> str:
        return f"pos-{tipo_recibo}-{recibo.pk}-{MOMENTO_MANUAL}"

    @classmethod
    def _preparar_evento(
        cls,
        user,
        recibo,
        empresa_id: int,
        tipo_recibo: str,
    ) -> tuple[EventEnvelope, EventoCola]:
        correlation_id = cls._correlation_id_manual(recibo, tipo_recibo)
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_POS,
                "documento_id": recibo.pk,
                "tipo_recibo_pos": tipo_recibo,
                "momento": MOMENTO_MANUAL,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )
        evento = EventOutboxService.registrar_local_publicado(
            stream_contabilidad(),
            envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=ORIGEN_POS,
            referencia_id=recibo.pk,
        )
        if evento.estado == EstadoEventoColaChoices.COMPLETADO:
            raise ContabilizarDocumentoManualError(
                "El recibo ya está contabilizado.",
                status_code=409,
                code="CTB_POS_MANUAL_YA",
            )
        return envelope, evento

    @staticmethod
    def _marcar_en_proceso(model, recibo_pk: int) -> None:
        model.objects.filter(
            pk=recibo_pk,
            estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
        ).update(
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        )

    @staticmethod
    def _respuesta_contabilizar(
        recibo,
        serializer_class,
        documento_ct_id: int,
        *,
        idempotente: bool,
        evento_cola_id: int | None = None,
    ) -> dict[str, Any]:
        serializer = serializer_class(recibo)
        return {
            "message": "Recibo contabilizado.",
            "mensaje": "Recibo contabilizado.",
            "data": {
                "recibo_id": recibo.pk,
                "documento_ct_id": documento_ct_id,
                "estado_interfaz_contabilidad": int(
                    recibo.estado_interfaz_contabilidad
                ),
                "idempotente": idempotente,
                "evento_cola_id": evento_cola_id,
                "recibo": serializer.data,
            },
        }


class RevertirContabilidadPosReciboManualService:
    @classmethod
    def ejecutar_ingreso(cls, user, recibo_id: int) -> dict[str, Any]:
        return cls._ejecutar(
            user,
            recibo_id,
            PosReciboIngreso,
            PosReciboIngresoReadSerializer,
            _INGRESO,
        )

    @classmethod
    def ejecutar_egreso(cls, user, recibo_id: int) -> dict[str, Any]:
        return cls._ejecutar(
            user,
            recibo_id,
            PosReciboEgreso,
            PosReciboEgresoReadSerializer,
            _EGRESO,
        )

    @classmethod
    def _ejecutar(
        cls,
        user,
        recibo_id: int,
        model,
        serializer_class,
        tipo_recibo: str,
    ) -> dict[str, Any]:
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo resolver la empresa del usuario.",
                code="CTB_POS_REV_EMPRESA",
            )

        with transaction.atomic(using=db_alias):
            recibo = cls._bloquear(model, recibo_id)
            cls._validar_revertir(user, recibo, tipo_recibo)
            documento_ct = ReversionInterfazContabilidadService._buscar_documento_ct(
                ORIGEN_POS,
                recibo.pk,
                tipo_recibo,
            )
            if documento_ct is None:
                raise ContabilizarDocumentoManualError(
                    "No hay comprobante contable asociado a este recibo.",
                    code="CTB_POS_REV_SIN_CT",
                )
            if documento_ct.anulado:
                model.objects.filter(pk=recibo.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
                    ),
                )
                recibo.refresh_from_db()
                return cls._respuesta_revertir(
                    recibo,
                    serializer_class,
                    documento_ct.pk,
                    idempotente=True,
                )

            envelope = EventEnvelope.create(
                EVENT_REVERTIR_CONTABILIDAD,
                tenant_id=int(empresa_id),
                payload={
                    "origen": ORIGEN_POS,
                    "documento_id": recibo.pk,
                    "tipo_recibo_pos": tipo_recibo,
                },
                correlation_id=f"rev-manual-pos-{tipo_recibo}-{recibo.pk}",
            )
            try:
                resultado = RevertirContabilidadService._procesar(envelope)
            except (
                ContabilizarDocumentoReglaError,
                ContabilizarDocumentoError,
                PeriodoClosedError,
                PeriodoNotFoundError,
                ContabilidadError,
            ) as exc:
                code, mensaje = _mensaje_excepcion(exc)
                raise ContabilizarDocumentoManualError(
                    mensaje,
                    status_code=400,
                    code=code,
                ) from exc

            if not resultado.get("procesado"):
                motivo = resultado.get("motivo") or "sin_documento_ct"
                raise ContabilizarDocumentoManualError(
                    "No se pudo revertir la contabilización del recibo.",
                    code=f"CTB_POS_REV_{motivo}",
                )

            recibo.refresh_from_db()
            return cls._respuesta_revertir(
                recibo,
                serializer_class,
                int(resultado.get("documento_ct_id") or documento_ct.pk),
                idempotente=bool(resultado.get("idempotente")),
            )

    @staticmethod
    def _bloquear(model, recibo_id: int):
        recibo = (
            model.objects.select_for_update(of=("self",)).filter(pk=recibo_id).first()
        )
        if recibo is None:
            raise ContabilizarDocumentoManualError(
                "No se encontró el recibo.",
                status_code=404,
                code="CTB_POS_REV_404",
            )
        return recibo

    @staticmethod
    def _validar_revertir(user, recibo, tipo_recibo: str) -> None:
        if recibo.anulado:
            raise ContabilizarDocumentoManualError(
                "El recibo está anulado.",
                code="CTB_POS_REV_ANULADO",
            )
        if not _modulo_activo(user):
            raise ContabilizarDocumentoManualError(
                "La empresa no tiene el módulo de contabilidad.",
                code="CTB_POS_REV_MODULO",
            )
        marcado = int(recibo.estado_interfaz_contabilidad) == INTERFAZADO
        tiene_ct = _documento_ct_vigente(recibo, tipo_recibo)
        if not marcado and tiene_ct is None:
            raise ContabilizarDocumentoManualError(
                "Solo puede revertir contabilidad cuando el recibo está "
                "contabilizado.",
                code="CTB_POS_REV_ESTADO",
            )

    @staticmethod
    def _respuesta_revertir(
        recibo,
        serializer_class,
        documento_ct_id: int,
        *,
        idempotente: bool,
    ) -> dict[str, Any]:
        serializer = serializer_class(recibo)
        return {
            "message": "Contabilización revertida. Puede volver a contabilizar.",
            "mensaje": "Contabilización revertida. Puede volver a contabilizar.",
            "data": {
                "recibo_id": recibo.pk,
                "documento_ct_id": documento_ct_id,
                "estado_interfaz_contabilidad": int(
                    recibo.estado_interfaz_contabilidad
                ),
                "idempotente": idempotente,
                "recibo": serializer.data,
            },
        }
