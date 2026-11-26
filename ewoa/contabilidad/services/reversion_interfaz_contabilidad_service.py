"""
Encola reversión contable al anular documentos origen (HU reversión automática).
"""

# pylint: disable=too-many-return-statements,protected-access

from __future__ import annotations

import logging
from typing import Any

from django.utils import timezone

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import INTERFAZADO
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_INVENTORY,
    ORIGEN_NOMINA,
    ORIGEN_POS,
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.queue.interfaz_contabilidad_outbox import (
    encolar_reversion_contabilidad_on_commit_seguro,
)
from ewoa.core.utils.plan_modulo import (
    _resolver_empresa_id,
    empresa_tiene_modulo_contabilidad,
)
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
LOG_PREFIX = "[CTB_REVERSION]"
_MOTIVO_DESCARTE_COLA_ELIMINACION = "documento_origen_eliminado"
_ESTADOS_EVENTO_DESCARTABLES = (
    EstadoEventoColaChoices.PENDIENTE_PUBLICAR,
    EstadoEventoColaChoices.PUBLICADO,
    EstadoEventoColaChoices.PROCESANDO,
    EstadoEventoColaChoices.ERROR,
    EstadoEventoColaChoices.PUBLICACION_FALLIDA,
)

_ORIGENES_VALIDOS = frozenset(
    {ORIGEN_INVENTORY, ORIGEN_CXC, ORIGEN_CXP, ORIGEN_POS, ORIGEN_NOMINA},
)


class ReversionInterfazContabilidadService:
    """
    Publica eventos de reversión contable tras anular el documento origen.
    """

    @classmethod
    def encolar_si_aplica(
        cls,
        user,
        *,
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None = None,
    ) -> dict[str, Any]:
        if origen not in _ORIGENES_VALIDOS:
            return {"aplica": False, "encolado": False, "motivo": "origen_invalido"}

        if not cls._origen_interfazado(origen, referencia_id, tipo_recibo_pos):
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "sin_contabilizacion_previa",
            }

        documento_ct = cls._buscar_documento_ct(origen, referencia_id, tipo_recibo_pos)
        if documento_ct is None:
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "sin_documento_ct",
            }
        if origen == ORIGEN_NOMINA:
            if not cls._comprobantes_nomina_vigentes(referencia_id):
                return {
                    "aplica": False,
                    "encolado": False,
                    "motivo": "documento_ct_ya_revertido",
                }
        elif documento_ct.anulado:
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "documento_ct_ya_revertido",
            }

        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            return {"aplica": False, "encolado": False, "motivo": "sin_empresa"}
        if not empresa_tiene_modulo_contabilidad(empresa_id):
            return {
                "aplica": False,
                "encolado": False,
                "motivo": "sin_modulo_contabilidad",
            }

        payload: dict[str, Any] = {
            "origen": origen,
            "documento_id": referencia_id,
        }
        if origen == ORIGEN_POS and tipo_recibo_pos:
            payload["tipo_recibo_pos"] = tipo_recibo_pos

        correlation_id = cls._correlation_id(origen, referencia_id, tipo_recibo_pos)
        envelope = EventEnvelope.create(
            EVENT_REVERTIR_CONTABILIDAD,
            tenant_id=empresa_id,
            payload=payload,
            correlation_id=correlation_id,
        )

        return encolar_reversion_contabilidad_on_commit_seguro(
            log_prefix=LOG_PREFIX,
            origen=origen,
            referencia_id=referencia_id,
            correlation_id=correlation_id,
            envelope=envelope,
            log_mensaje=(
                "%s encolado origen=%s ref_id=%s tenant=%s stream=%s evento_cola_id=%s"
            ),
            log_args=(LOG_PREFIX, origen, referencia_id, empresa_id),
            respuesta_ok=(
                {"tipo_recibo_pos": tipo_recibo_pos} if tipo_recibo_pos else None
            ),
        )

    @classmethod
    def revertir_inventario_al_eliminar(
        cls, user, documento: Documento
    ) -> dict[str, Any]:
        """Anula ``DocumentoCt`` y descarta colas antes del DELETE físico del documento.

        La anulación lógica sigue prohibida en electrónicos; el DELETE físico (solo
        admin, FE no enviada a DIAN) sí revierte contabilidad. El período del documento
        debe estar abierto (lo valida ``delete_documento`` antes).
        """
        return cls._revertir_origen_al_eliminar(user, ORIGEN_INVENTORY, documento.id)

    @classmethod
    def revertir_recibo_cxc_al_eliminar(cls, user, recibo_id: int) -> dict[str, Any]:
        """
        Anula CT y descarta colas antes del DELETE físico del recibo CxC.
        """
        return cls._revertir_origen_al_eliminar(user, ORIGEN_CXC, recibo_id)

    @classmethod
    def revertir_egreso_cxp_al_eliminar(cls, user, egreso_id: int) -> dict[str, Any]:
        """
        Anula CT y descarta colas antes del DELETE físico del egreso CxP.
        """
        return cls._revertir_origen_al_eliminar(user, ORIGEN_CXP, egreso_id)

    @classmethod
    def _revertir_origen_al_eliminar(
        cls,
        user,
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None = None,
    ) -> dict[str, Any]:
        if origen not in _ORIGENES_VALIDOS:
            return {"aplica": False, "motivo": "origen_invalido"}

        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            return {"aplica": False, "motivo": "sin_empresa"}
        if not empresa_tiene_modulo_contabilidad(empresa_id):
            return {"aplica": False, "motivo": "sin_modulo_contabilidad"}

        eventos_descartados = cls._descartar_eventos_contabilizar_pendientes(
            tenant_id=int(empresa_id),
            origen=origen,
            referencia_id=referencia_id,
        )

        if origen == ORIGEN_NOMINA:
            revertidos = cls._anular_comprobantes_nomina_sync(referencia_id)
            if revertidos:
                cls._marcar_nomina_sin_interfazar(referencia_id)
            return {
                "aplica": True,
                "revertido_ct": bool(revertidos),
                "documento_ct_ids": revertidos,
                "eventos_descartados": eventos_descartados,
            }

        documento_ct = cls._buscar_documento_ct(origen, referencia_id, tipo_recibo_pos)
        if documento_ct is None or documento_ct.anulado:
            return {
                "aplica": True,
                "revertido_ct": False,
                "eventos_descartados": eventos_descartados,
            }

        from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
        from ewoa.contabilidad.services.revertir_contabilidad_service import (
            RevertirContabilidadService,
        )

        ct_user = RevertirContabilidadService._resolver_usuario(documento_ct)
        DocumentoCtService.anular(ct_user, documento_ct.pk)
        logger.info(
            "%s eliminación física anuló documento_ct=%s origen=%s ref=%s",
            LOG_PREFIX,
            documento_ct.pk,
            origen,
            referencia_id,
        )
        return {
            "aplica": True,
            "revertido_ct": True,
            "documento_ct_id": documento_ct.pk,
            "eventos_descartados": eventos_descartados,
        }

    @classmethod
    def _descartar_eventos_contabilizar_pendientes(
        cls,
        *,
        tenant_id: int,
        origen: str,
        referencia_id: int,
    ) -> int:
        now = timezone.now()
        qs = EventoCola.objects.filter(
            dominio=DOMINIO_CONTABILIDAD,
            tenant_id=tenant_id,
            origen=origen,
            referencia_id=referencia_id,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            estado__in=_ESTADOS_EVENTO_DESCARTABLES,
        )
        count = qs.count()
        if not count:
            return 0
        qs.update(
            estado=EstadoEventoColaChoices.COMPLETADO,
            ultimo_error=_MOTIVO_DESCARTE_COLA_ELIMINACION,
            procesado_en=now,
            updated_at=now,
        )
        return count

    @staticmethod
    def _correlation_id(
        origen: str, referencia_id: int, tipo_recibo_pos: str | None
    ) -> str:
        if origen == ORIGEN_POS and tipo_recibo_pos:
            return f"rev-{origen}-{tipo_recibo_pos}-{referencia_id}"
        return f"rev-{origen}-{referencia_id}"

    @classmethod
    def _origen_interfazado(
        cls,
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None,
    ) -> bool:
        if origen == ORIGEN_INVENTORY:
            return Documento.objects.filter(
                pk=referencia_id,
                estado_interfaz_contabilidad=EstadoInvChoices.INTERFAZADO,
            ).exists()
        if origen == ORIGEN_CXC:
            return ReciboCaja.objects.filter(
                pk=referencia_id,
                estado_interfaz_contabilidad=EstadoCxcChoices.INTERFAZADO,
            ).exists()
        if origen == ORIGEN_CXP:
            return EgresoPago.objects.filter(
                pk=referencia_id,
                estado_interfaz_contabilidad=EstadoCxpChoices.INTERFAZADO,
            ).exists()
        if origen == ORIGEN_POS:
            if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
                return PosReciboIngreso.objects.filter(
                    pk=referencia_id,
                    estado_interfaz_contabilidad=EstadoPosChoices.INTERFAZADO,
                ).exists()
            if tipo_recibo_pos == TIPO_RECIBO_POS_EGRESO:
                return PosReciboEgreso.objects.filter(
                    pk=referencia_id,
                    estado_interfaz_contabilidad=EstadoPosChoices.INTERFAZADO,
                ).exists()
        if origen == ORIGEN_NOMINA:
            return NominaEncabezado.objects.filter(
                pk=referencia_id,
                estado_interfaz_contabilidad=INTERFAZADO,
            ).exists()
        return False

    @classmethod
    def _buscar_documento_ct(
        cls,
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None,
    ) -> DocumentoCt | None:
        documento = cls._buscar_documento_ct_vigente(
            origen, referencia_id, tipo_recibo_pos
        )
        if documento is not None:
            return documento
        return cls._buscar_documento_ct_cualquiera(
            origen, referencia_id, tipo_recibo_pos
        )

    @classmethod
    def _buscar_documento_ct_vigente(
        cls,
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None,
    ) -> DocumentoCt | None:
        qs = cls._queryset_documento_ct_por_origen(
            origen, referencia_id, tipo_recibo_pos
        )
        if qs is None:
            return None
        return qs.filter(anulado=False).order_by("-id").first()

    @classmethod
    def _buscar_documento_ct_cualquiera(
        cls,
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None,
    ) -> DocumentoCt | None:
        qs = cls._queryset_documento_ct_por_origen(
            origen, referencia_id, tipo_recibo_pos
        )
        if qs is None:
            return None
        return qs.order_by("-id").first()

    @classmethod
    def _queryset_documento_ct_por_origen(
        cls,
        origen: str,
        referencia_id: int,
        tipo_recibo_pos: str | None,
    ):
        if origen == ORIGEN_INVENTORY:
            return DocumentoCt.objects.filter(
                documento_inv_origen_id=referencia_id,
            )
        if origen == ORIGEN_CXC:
            return DocumentoCt.objects.filter(recibo_origen_id=referencia_id)
        if origen == ORIGEN_CXP:
            return DocumentoCt.objects.filter(
                comp_egreso_origen_id=referencia_id,
            )
        if origen == ORIGEN_POS:
            if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
                return DocumentoCt.objects.filter(
                    pos_recibo_ingreso_origen_id=referencia_id,
                )
            if tipo_recibo_pos == TIPO_RECIBO_POS_EGRESO:
                return DocumentoCt.objects.filter(
                    pos_recibo_egreso_origen_id=referencia_id,
                )
        if origen == ORIGEN_NOMINA:
            ids = cls._ids_comprobantes_nomina(referencia_id)
            if not ids:
                return None
            return DocumentoCt.objects.filter(pk__in=ids)
        return None

    @staticmethod
    def _ids_comprobantes_nomina(encabezado_id: int) -> list[int]:
        enc = (
            NominaEncabezado.objects.filter(pk=encabezado_id)
            .only(
                "documento_ct_nom_id",
                "documento_ct_prv_id",
                "documento_ct_par_id",
            )
            .first()
        )
        if enc is None:
            return []
        return [
            pk
            for pk in (
                enc.documento_ct_nom_id,
                enc.documento_ct_prv_id,
                enc.documento_ct_par_id,
            )
            if pk
        ]

    @classmethod
    def _comprobantes_nomina_vigentes(cls, encabezado_id: int) -> list[DocumentoCt]:
        ids = cls._ids_comprobantes_nomina(encabezado_id)
        if not ids:
            return []
        return list(
            DocumentoCt.objects.filter(pk__in=ids, anulado=False).order_by("id")
        )

    @classmethod
    def _anular_comprobantes_nomina_sync(
        cls,
        encabezado_id: int,
    ) -> list[int]:
        docs = cls._comprobantes_nomina_vigentes(encabezado_id)
        if not docs:
            return []
        from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
        from ewoa.contabilidad.services.revertir_contabilidad_service import (
            RevertirContabilidadService,
        )

        ct_user = RevertirContabilidadService._resolver_usuario(docs[0])
        revertidos: list[int] = []
        for doc in docs:
            DocumentoCtService.anular(ct_user, doc.pk)
            revertidos.append(doc.pk)
            logger.info(
                "%s nómina anuló documento_ct=%s enc=%s",
                LOG_PREFIX,
                doc.pk,
                encabezado_id,
            )
        return revertidos

    @staticmethod
    def _marcar_nomina_sin_interfazar(encabezado_id: int) -> None:
        from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
            SIN_INTERFAZAR,
        )

        NominaEncabezado.objects.filter(pk=encabezado_id).update(
            estado_interfaz_contabilidad=SIN_INTERFAZAR,
        )
