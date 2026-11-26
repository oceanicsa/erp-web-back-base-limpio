"""
Reversión síncrona de contabilidad de un documento inventario (menú ⋮).
"""

# pylint: disable=protected-access

from __future__ import annotations

from typing import Any

from django.db import transaction

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.contabilidad.constants.estado_interfaz_contabilidad import INTERFAZADO
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_INVENTORY,
)
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoError,
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
    _mensaje_excepcion,
    _modulo_contabilidad_activo,
)
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.core.queue import EventEnvelope
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.core.utils.plan_modulo import _resolver_empresa_id
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.serializers.documentos import DocumentoReadSerializer
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_requiere_interfaz_contabilidad,
)


class RevertirContabilidadDocumentoManualService:
    @classmethod
    def ejecutar(cls, user, documento_id: int) -> dict[str, Any]:
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = _resolver_empresa_id(user)
        if empresa_id is None:
            raise ContabilizarDocumentoManualError(
                "No se pudo resolver la empresa del usuario.",
                code="CTB_REV_MANUAL_EMPRESA",
            )

        with transaction.atomic(using=db_alias):
            documento = cls._bloquear(documento_id)
            cls._validar_previo(user, documento)
            documento_ct = ReversionInterfazContabilidadService._buscar_documento_ct(
                ORIGEN_INVENTORY,
                documento.pk,
                None,
            )
            if documento_ct is None:
                raise ContabilizarDocumentoManualError(
                    "No hay comprobante contable asociado a este documento.",
                    code="CTB_REV_MANUAL_SIN_CT",
                )
            if documento_ct.anulado:
                Documento.objects.filter(pk=documento.pk).update(
                    estado_interfaz_contabilidad=(
                        EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
                    ),
                )
                documento.refresh_from_db()
                return cls._respuesta(documento, documento_ct.pk, idempotente=True)

            envelope = EventEnvelope.create(
                EVENT_REVERTIR_CONTABILIDAD,
                tenant_id=int(empresa_id),
                payload={
                    "origen": ORIGEN_INVENTORY,
                    "documento_id": documento.pk,
                },
                correlation_id=f"rev-manual-inv-{documento.pk}",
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
                if isinstance(exc, PeriodoClosedError):
                    mensaje = (
                        "El período contable del comprobante está cerrado. "
                        "No se puede revertir la contabilización."
                    )
                    code = "CTB_REV_PERIODO_CERRADO"
                raise ContabilizarDocumentoManualError(
                    mensaje,
                    status_code=400,
                    code=code,
                ) from exc

            if not resultado.get("procesado"):
                motivo = resultado.get("motivo") or "sin_documento_ct"
                raise ContabilizarDocumentoManualError(
                    "No se pudo revertir la contabilización del documento.",
                    code=f"CTB_REV_{motivo}",
                )

            documento.refresh_from_db()
            return cls._respuesta(
                documento,
                int(resultado.get("documento_ct_id") or documento_ct.pk),
                idempotente=bool(resultado.get("idempotente")),
            )

    @staticmethod
    def _bloquear(documento_id: int) -> Documento:
        documento = (
            Documento.objects.select_for_update(of=("self",))
            .select_related("tipo_de_documento")
            .filter(pk=documento_id)
            .first()
        )
        if documento is None:
            raise ContabilizarDocumentoManualError(
                "No se encontró el documento.",
                status_code=404,
                code="CTB_REV_MANUAL_404",
            )
        return documento

    @staticmethod
    def _validar_previo(user, documento: Documento) -> None:
        if not documento_requiere_interfaz_contabilidad(documento):
            raise ContabilizarDocumentoManualError(
                "El tipo de documento no tiene interfaz a contabilidad.",
                code="CTB_REV_MANUAL_MODO",
            )
        if documento.esta_anulado():
            raise ContabilizarDocumentoManualError(
                "El documento está anulado.",
                code="CTB_REV_MANUAL_ANULADO",
            )
        if not _modulo_contabilidad_activo(user):
            raise ContabilizarDocumentoManualError(
                "La empresa no tiene el módulo de contabilidad.",
                code="CTB_REV_MANUAL_MODULO",
            )
        if documento.estado_interfaz_contabilidad != INTERFAZADO:
            raise ContabilizarDocumentoManualError(
                "Solo puede revertir contabilidad cuando el documento está "
                "contabilizado.",
                code="CTB_REV_MANUAL_ESTADO",
            )

    @staticmethod
    def _respuesta(
        documento: Documento,
        documento_ct_id: int,
        *,
        idempotente: bool,
    ) -> dict[str, Any]:
        serializer = DocumentoReadSerializer(documento)
        estado = int(documento.estado_interfaz_contabilidad)
        return {
            "message": "Contabilización revertida. Puede volver a contabilizar.",
            "mensaje": "Contabilización revertida. Puede volver a contabilizar.",
            "data": {
                "documento_id": documento.pk,
                "documento_ct_id": documento_ct_id,
                "estado_interfaz_contabilidad": estado,
                "idempotente": idempotente,
                "documento": serializer.data,
            },
        }
