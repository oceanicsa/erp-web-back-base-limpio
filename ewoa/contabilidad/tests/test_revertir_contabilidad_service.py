"""Pruebas reversión automática de contabilización al anular documentos."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_INVENTORY,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.contabilidad.tests.test_contabilizar_documento_service import (
    PATCH_TENANT_DB,
    _setup_documento_contabilizable,
    _user_contabilidad,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.inventory.models.documentos import EstadoInterfazContabilidadChoices
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.users.tests.factories import UserFactory

PATCH_TENANT_DB_REVERTIR = (
    "ewoa.contabilidad.services.revertir_contabilidad_service.get_company_db_name"
)
PATCH_MODULO = (
    "ewoa.contabilidad.services.reversion_interfaz_contabilidad_service."
    "empresa_tiene_modulo_contabilidad"
)
PATCH_EMPRESA = (
    "ewoa.contabilidad.services.reversion_interfaz_contabilidad_service."
    "_resolver_empresa_id"
)
PATCH_PUBLISH = "ewoa.core.queue.outbox.EventPublisher.publish"


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


@pytest.fixture
def tenant_db_default():
    with (
        patch(PATCH_TENANT_DB, return_value="default"),
        patch(PATCH_TENANT_DB_REVERTIR, return_value="default"),
    ):
        yield


@pytest.fixture
def on_commit_flush():
    callbacks: list = []

    def _capture(func):
        callbacks.append(func)

    def _flush():
        pending = list(callbacks)
        callbacks.clear()
        for callback in pending:
            callback()

    with patch("django.db.transaction.on_commit", side_effect=_capture):
        yield _flush


@pytest.fixture
def empresa_contabilidad():
    with (
        patch(PATCH_EMPRESA, return_value=1),
        patch(PATCH_MODULO, return_value=True),
    ):
        yield


def _contabilizar_documento(doc) -> DocumentoCt:
    envelope = EventEnvelope.create(
        EVENT_CONTABILIZAR_DOCUMENTO,
        tenant_id=1,
        payload={
            "origen": ORIGEN_INVENTORY,
            "documento_id": doc.id,
            "momento": "cerrar",
        },
        correlation_id=f"inv-doc-{doc.id}-cerrar",
    )
    with patch(
        "ewoa.contabilidad.services.contabilizar_documento_service."
        "ContabilizarDocumentoService._notificar_exito_si_aplica"
    ):
        ContabilizarDocumentoService.procesar_envelope(envelope)
    doc.refresh_from_db()
    return DocumentoCt.objects.get(documento_inv_origen_id=doc.id)


def _user_anular_inventario():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="delete_documento",
        content_type__app_label="inventory",
    )
    user.user_permissions.add(perm)
    return user


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestReversionInterfazContabilidadService:
    def test_encola_si_interfazado(
        self, tenant_db_default, empresa_contabilidad, on_commit_flush
    ):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        _contabilizar_documento(doc)
        doc.anulado = True
        doc.save(update_fields=["anulado"])

        with patch(PATCH_PUBLISH, return_value="1-0") as mock_publish:
            out = ReversionInterfazContabilidadService.encolar_si_aplica(
                user,
                origen=ORIGEN_INVENTORY,
                referencia_id=doc.id,
            )
            on_commit_flush()

        assert out["aplica"] is True
        assert out["encolado"] is True
        mock_publish.assert_called_once()
        evento = EventoCola.objects.get(
            correlation_id=f"rev-{ORIGEN_INVENTORY}-{doc.id}"
        )
        assert evento.event_type == EVENT_REVERTIR_CONTABILIDAD
        assert evento.estado == EstadoEventoColaChoices.PUBLICADO

    def test_no_encola_sin_interfazado(self, empresa_contabilidad):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        doc.estado_interfaz_contabilidad = (
            EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        doc.save(update_fields=["estado_interfaz_contabilidad"])

        out = ReversionInterfazContabilidadService.encolar_si_aplica(
            user,
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
        )
        assert out["encolado"] is False
        assert out["motivo"] == "sin_contabilizacion_previa"


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestRevertirContabilidadService:
    def test_procesar_envelope_anula_documento_ct(self, tenant_db_default):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        documento_ct = _contabilizar_documento(doc)
        assert documento_ct.items.exists()

        correlation = f"rev-{ORIGEN_INVENTORY}-{doc.id}"
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_REVERTIR_CONTABILIDAD,
            tenant_id=1,
            correlation_id=correlation,
            stream="erp_events:contabilidad",
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        envelope = EventEnvelope.create(
            EVENT_REVERTIR_CONTABILIDAD,
            tenant_id=1,
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            correlation_id=correlation,
        )

        resultado = RevertirContabilidadService.procesar_envelope(envelope)

        assert resultado["procesado"] is True
        documento_ct.refresh_from_db()
        assert documento_ct.anulado is True
        assert documento_ct.items.count() == 0
        assert DocumentoCtAnuladoItem.objects.filter(documento=documento_ct).exists()
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )

    def test_idempotente_no_reanula(self, tenant_db_default):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        documento_ct = _contabilizar_documento(doc)

        correlation = f"rev-{ORIGEN_INVENTORY}-{doc.id}-dup"
        envelope = EventEnvelope.create(
            EVENT_REVERTIR_CONTABILIDAD,
            tenant_id=1,
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            correlation_id=correlation,
        )

        RevertirContabilidadService.procesar_envelope(envelope)
        archivados = DocumentoCtAnuladoItem.objects.filter(
            documento=documento_ct,
        ).count()

        resultado = RevertirContabilidadService.procesar_envelope(envelope)

        assert resultado["idempotente"] is True
        assert (
            DocumentoCtAnuladoItem.objects.filter(documento=documento_ct).count()
            == archivados
        )


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestAnularDocumentoEncolaReversion:
    def test_anular_documento_encola_reversion(
        self, tenant_db_default, empresa_contabilidad, on_commit_flush
    ):
        user_ctb = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user_ctb)
        _contabilizar_documento(doc)

        user_anular = _user_anular_inventario()
        with patch(PATCH_PUBLISH, return_value="2-0") as mock_publish:
            DocumentoService.anular_documento(user_anular, doc.id)
            on_commit_flush()

        doc.refresh_from_db()
        assert doc.anulado is True
        mock_publish.assert_called_once()
        evento = EventoCola.objects.get(
            event_type=EVENT_REVERTIR_CONTABILIDAD,
            referencia_id=doc.id,
        )
        assert evento.origen == ORIGEN_INVENTORY
