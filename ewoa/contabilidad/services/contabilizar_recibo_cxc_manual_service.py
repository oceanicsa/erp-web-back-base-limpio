"""
Contabilización síncrona de recibos / notas CxC.
"""

# pylint: disable=protected-access,duplicate-code

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    ESTADOS_REENCOLABLES_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    MOMENTO_MANUAL,
    ORIGEN_CXC,
    payload_usuario_disparador,
    stream_contabilidad,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
    _mensaje_excepcion,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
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
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices, ReciboCaja
from ewoa.cxc.serializers.recibo_cxc import ReciboCajaReadSerializer
from ewoa.cxc.utils.interfaz_contabilidad import (
    recibo_cxc_tiene_detalle_contabilizable,
    recibo_cxc_tiene_movimiento_contable,
    tipo_recibo_cxc_contabiliza,
)


def _modulo_activo(user) -> bool:
    return empresa_tiene_modulo_contabilidad_para_usuario(user)


class ContabilizarReciboCxcManualService:
    @classmethod
    def ejecutar(cls, user, recibo_id: int) -> dict[str, Any]:
        error_regla: Exception | None = None
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo resolver la empresa del usuario.",
                code="CTB_CXC_MANUAL_EMPRESA",
            )
        envelope: EventEnvelope | None = None
        evento: EventoCola | None = None
        with transaction.atomic(using=db_alias):
            recibo = cls._bloquear(recibo_id)
            cls._validar_previo(user, recibo)
            from ewoa.cxc.utils.interfaz_contabilidad import (
                recibo_cxc_sincronizar_estado_interfaz_si_desfasado,
                recibo_cxc_tiene_asiento_ct_vigente,
            )

            if recibo_cxc_tiene_asiento_ct_vigente(recibo):
                raise ContabilizarDocumentoManualError(
                    "El documento ya está contabilizado.",
                    status_code=409,
                    code="CTB_CXC_MANUAL_YA",
                )
            recibo_cxc_sincronizar_estado_interfaz_si_desfasado(recibo)
            existente = (
                DocumentoCt.objects.filter(
                    recibo_origen_id=recibo.pk,
                    anulado=False,
                )
                .only("pk")
                .first()
            )
            if existente is not None:
                ReciboCaja.objects.filter(pk=recibo.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.INTERFAZADO
                    ),
                )
                recibo.refresh_from_db()
                return cls._respuesta(recibo, existente.pk, idempotente=True)

            envelope, evento = cls._preparar_evento_manual(
                user,
                recibo,
                int(empresa_id),
            )
            cls._marcar_en_proceso(recibo)
            EventOutboxService.marcar_procesando(evento.pk)
            try:
                with transaction.atomic(using=db_alias):
                    resultado = ContabilizarDocumentoService._procesar_cxc(
                        envelope,
                        evento,
                    )
            except (
                ContabilizarDocumentoError,
                PeriodoClosedError,
                PeriodoNotFoundError,
                ContabilidadError,
            ) as exc:
                ReciboCaja.objects.filter(pk=recibo.pk).update(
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
                return cls._respuesta(
                    recibo,
                    int(resultado.get("documento_ct_id") or 0),
                    idempotente=bool(resultado.get("idempotente")),
                    evento_cola_id=evento.pk,
                )

        if error_regla is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo contabilizar el documento CxC.",
            )
        code, mensaje = _mensaje_excepcion(error_regla)
        raise ContabilizarDocumentoManualError(
            mensaje,
            status_code=400,
            code=code,
        )

    @staticmethod
    def _bloquear(recibo_id: int) -> ReciboCaja:
        recibo = (
            ReciboCaja.objects.select_for_update(of=("self",))
            .select_related("bodega", "tercero")
            .filter(pk=recibo_id)
            .first()
        )
        if recibo is None:
            raise ContabilizarDocumentoManualError(
                "No se encontró el recibo.",
                status_code=404,
                code="CTB_CXC_MANUAL_404",
            )
        return recibo

    @staticmethod
    def _validar_previo(user, recibo: ReciboCaja) -> None:
        if not tipo_recibo_cxc_contabiliza(recibo.tipo_documento_recibo):
            raise ContabilizarDocumentoManualError(
                "Este tipo de documento CxC no tiene contabilización automática.",
                code="CTB_CXC_MANUAL_TIPO",
            )
        if recibo.anulado:
            raise ContabilizarDocumentoManualError(
                "El documento está anulado.",
                code="CTB_CXC_MANUAL_ANULADO",
            )
        if not recibo_cxc_tiene_movimiento_contable(recibo):
            raise ContabilizarDocumentoManualError(
                "El documento no tiene movimiento contabilizable.",
                code="CTB_CXC_MANUAL_DETALLE",
            )
        if not recibo_cxc_tiene_detalle_contabilizable(recibo):
            raise ContabilizarDocumentoManualError(
                "Este recibo solo incluye facturas de saldo inicial (importación). "
                "El asiento no se genera de forma automática: regístrelo en "
                "Contabilidad → Comprobantes o cobre facturas FEP habituales.",
                code="CTB_CXC_MANUAL_SICXC",
            )
        if not _modulo_activo(user):
            raise ContabilizarDocumentoManualError(
                "La empresa no tiene el módulo de contabilidad.",
                code="CTB_CXC_MANUAL_MODULO",
            )

    @staticmethod
    def _correlation_id_manual(recibo: ReciboCaja) -> str:
        tipo = recibo.tipo_documento_recibo
        return f"cxc-{tipo}-{recibo.pk}-{MOMENTO_MANUAL}"

    @classmethod
    def _preparar_evento_manual(
        cls,
        user,
        recibo: ReciboCaja,
        empresa_id: int,
    ) -> tuple[EventEnvelope, EventoCola]:
        correlation_id = cls._correlation_id_manual(recibo)
        tipo_doc = recibo.tipo_documento_recibo
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=empresa_id,
            payload={
                "origen": ORIGEN_CXC,
                "documento_id": recibo.pk,
                "tipo_documento_recibo": tipo_doc,
                "momento": MOMENTO_MANUAL,
                **payload_usuario_disparador(user),
            },
            correlation_id=correlation_id,
        )
        evento = EventOutboxService.registrar_local_publicado(
            stream_contabilidad(),
            envelope,
            dominio=DOMINIO_CONTABILIDAD,
            origen=ORIGEN_CXC,
            referencia_id=recibo.pk,
        )
        if evento.estado == EstadoEventoColaChoices.COMPLETADO:
            raise ContabilizarDocumentoManualError(
                "El documento ya está contabilizado.",
                status_code=409,
                code="CTB_CXC_MANUAL_YA",
            )
        return envelope, evento

    @staticmethod
    def _marcar_en_proceso(recibo: ReciboCaja) -> None:
        ReciboCaja.objects.filter(
            pk=recibo.pk,
            estado_interfaz_contabilidad__in=ESTADOS_REENCOLABLES_CONTABILIDAD,
        ).update(
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        )

    @staticmethod
    def _respuesta(
        recibo: ReciboCaja,
        documento_ct_id: int,
        *,
        idempotente: bool,
        evento_cola_id: int | None = None,
    ) -> dict[str, Any]:
        serializer = ReciboCajaReadSerializer(recibo)
        return {
            "message": "Documento contabilizado.",
            "mensaje": "Documento contabilizado.",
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
