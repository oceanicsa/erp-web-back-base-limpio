"""
Reversión automática de contabilización al anular documentos origen.
"""

# pylint: disable=protected-access

from __future__ import annotations

import logging
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import SIN_INTERFAZAR
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_NOMINA,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.queue.envelope import EventEnvelope
from ewoa.core.queue.outbox import EventOutboxService
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices as EstadoCxcChoices
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.cxp.models.egreso_pago import EgresoPago
from ewoa.cxp.models.egreso_pago import (
    EstadoInterfazContabilidadChoices as EstadoCxpChoices,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.documentos import (
    EstadoInterfazContabilidadChoices as EstadoInvChoices,
)
from ewoa.nomina.models.liquidacion import NominaEncabezado
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices as EstadoPosChoices,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso

logger = logging.getLogger(__name__)
LOG_PREFIX = "[CTB_REVERSION_CONSUMIDOR]"

User = get_user_model()


class RevertirContabilidadService:
    """
    Procesa eventos ``revertir.contabilidad`` anulando el ``DocumentoCt`` origen.
    """

    @classmethod
    def procesar_envelope(cls, envelope: EventEnvelope) -> dict[str, Any]:
        if envelope.event_type != EVENT_REVERTIR_CONTABILIDAD:
            return {"procesado": False, "motivo": "event_type_ignorado"}

        db_alias = get_company_db_name(envelope.tenant_id)
        if not db_alias:
            raise ContabilizarDocumentoError(
                "CTBREV_020",
                f"No se resolvió BD para tenant {envelope.tenant_id}.",
            )

        set_current_db_name(db_alias)
        evento: EventoCola | None = None
        try:
            evento = EventOutboxService.buscar_por_correlation(
                envelope.tenant_id,
                envelope.correlation_id,
            )

            resultado: dict[str, Any] | None = None
            with transaction.atomic(using=db_alias):
                if evento is not None:
                    EventOutboxService.marcar_procesando(evento.pk)
                resultado = cls._procesar(envelope)
                if evento is not None:
                    EventOutboxService.marcar_completado(evento.pk)

            return resultado or {"procesado": False}
        except ContabilizarDocumentoReglaError as exc:
            cls._registrar_fallo_regla(envelope, evento, exc)
            return {
                "procesado": False,
                "error": exc.code,
                "mensaje": exc.message,
            }
        finally:
            clear_current_db_name()

    @classmethod
    def _procesar(cls, envelope: EventEnvelope) -> dict[str, Any]:
        payload = envelope.payload or {}
        origen = payload.get("origen")
        referencia_id = payload.get("documento_id")
        tipo_recibo_pos = payload.get("tipo_recibo_pos")

        if not origen or not referencia_id:
            raise ContabilizarDocumentoReglaError(
                "CTBREV_021",
                "El evento no incluye origen o documento_id.",
            )

        if origen == ORIGEN_NOMINA:
            return cls._procesar_reversion_nomina(int(referencia_id))

        documento_ct = ReversionInterfazContabilidadService._buscar_documento_ct(
            origen,
            int(referencia_id),
            tipo_recibo_pos,
        )
        if documento_ct is None:
            logger.info(
                "%s sin documento_ct origen=%s ref=%s",
                LOG_PREFIX,
                origen,
                referencia_id,
            )
            return {"procesado": False, "motivo": "sin_documento_ct"}

        if documento_ct.anulado:
            cls._marcar_origen_sin_interfazar(
                origen, int(referencia_id), tipo_recibo_pos
            )
            logger.info(
                "%s idempotente documento_ct=%s origen=%s ref=%s",
                LOG_PREFIX,
                documento_ct.pk,
                origen,
                referencia_id,
            )
            return {
                "procesado": True,
                "idempotente": True,
                "documento_ct_id": documento_ct.pk,
            }

        user = cls._resolver_usuario(documento_ct)
        DocumentoCtService.anular(user, documento_ct.pk)
        cls._marcar_origen_sin_interfazar(origen, int(referencia_id), tipo_recibo_pos)

        logger.info(
            "%s ok documento_ct=%s origen=%s ref=%s",
            LOG_PREFIX,
            documento_ct.pk,
            origen,
            referencia_id,
        )
        return {
            "procesado": True,
            "documento_ct_id": documento_ct.pk,
        }

    @classmethod
    def _procesar_reversion_nomina(cls, encabezado_id: int) -> dict[str, Any]:
        vigentes = ReversionInterfazContabilidadService._comprobantes_nomina_vigentes(
            encabezado_id,
        )
        ids_todos = ReversionInterfazContabilidadService._ids_comprobantes_nomina(
            encabezado_id,
        )
        if not ids_todos:
            logger.info(
                "%s sin comprobantes enc=%s",
                LOG_PREFIX,
                encabezado_id,
            )
            return {"procesado": False, "motivo": "sin_documento_ct"}

        if not vigentes:
            ReversionInterfazContabilidadService._marcar_nomina_sin_interfazar(
                encabezado_id,
            )
            logger.info(
                "%s idempotente nómina enc=%s",
                LOG_PREFIX,
                encabezado_id,
            )
            return {
                "procesado": True,
                "idempotente": True,
                "documento_ct_ids": ids_todos,
            }

        user = cls._resolver_usuario(vigentes[0])
        anulados: list[int] = []
        for doc in vigentes:
            DocumentoCtService.anular(user, doc.pk)
            anulados.append(doc.pk)
        ReversionInterfazContabilidadService._marcar_nomina_sin_interfazar(
            encabezado_id,
        )
        logger.info(
            "%s ok nómina enc=%s ct=%s",
            LOG_PREFIX,
            encabezado_id,
            anulados,
        )
        return {
            "procesado": True,
            "documento_ct_ids": anulados,
        }

    @staticmethod
    def _resolver_usuario(documento_ct: DocumentoCt):
        user = documento_ct.usuario
        if user is not None and getattr(user, "is_authenticated", False):
            if user.has_perm("contabilidad.change_documentoct"):
                return user
        fallback = (
            User.objects.filter(is_superuser=True, is_active=True)
            .order_by("id")
            .first()
        )
        if fallback is None:
            raise ContabilizarDocumentoReglaError(
                "CTBREV_025",
                "No hay usuario con permisos para anular comprobantes contables.",
            )
        return fallback

    @staticmethod
    def _marcar_origen_sin_interfazar(
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None,
    ) -> None:
        if origen == ORIGEN_INVENTORY:
            Documento.objects.filter(pk=referencia_id).update(
                estado_interfaz_contabilidad=EstadoInvChoices.SIN_INTERFAZAR,
            )
        elif origen == ORIGEN_CXC:
            ReciboCaja.objects.filter(pk=referencia_id).update(
                estado_interfaz_contabilidad=EstadoCxcChoices.SIN_INTERFAZAR,
            )
        elif origen == ORIGEN_CXP:
            EgresoPago.objects.filter(pk=referencia_id).update(
                estado_interfaz_contabilidad=EstadoCxpChoices.SIN_INTERFAZAR,
            )
        elif origen == ORIGEN_POS:
            if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
                PosReciboIngreso.objects.filter(pk=referencia_id).update(
                    estado_interfaz_contabilidad=EstadoPosChoices.SIN_INTERFAZAR,
                )
            elif tipo_recibo_pos == TIPO_RECIBO_POS_EGRESO:
                PosReciboEgreso.objects.filter(pk=referencia_id).update(
                    estado_interfaz_contabilidad=EstadoPosChoices.SIN_INTERFAZAR,
                )
        elif origen == ORIGEN_NOMINA:
            NominaEncabezado.objects.filter(pk=referencia_id).update(
                estado_interfaz_contabilidad=SIN_INTERFAZAR,
            )

    @classmethod
    def _registrar_fallo_regla(
        cls,
        envelope: EventEnvelope,
        evento: EventoCola | None,
        exc: ContabilizarDocumentoReglaError,
    ) -> None:
        if evento is not None:
            EventOutboxService.marcar_error(
                evento.pk,
                f"{exc.code}: {exc.message}",
            )
        logger.warning(
            "%s fallo regla code=%s msg=%s correlation=%s",
            LOG_PREFIX,
            exc.code,
            exc.message,
            envelope.correlation_id,
        )
