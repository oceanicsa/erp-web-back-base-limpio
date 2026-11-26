"""
Eliminación física de inventario con reversión contable (no electrónico).
"""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_INVENTORY,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.tests.test_revertir_contabilidad_service import (
    PATCH_EMPRESA,
    PATCH_MODULO,
    PATCH_TENANT_DB,
    PATCH_TENANT_DB_REVERTIR,
    _contabilizar_documento,
    _setup_documento_contabilizable,
    _user_contabilidad,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import TipoDocumentoFactory
from ewoa.users.tests.factories import UserFactory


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
def empresa_contabilidad():
    with (
        patch(PATCH_EMPRESA, return_value=1),
        patch(PATCH_MODULO, return_value=True),
    ):
        yield


def _user_delete_documento():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="delete_documento",
        content_type__app_label="inventory",
    )
    user.user_permissions.add(perm)
    return user


def _user_admin_delete():
    user = UserFactory(is_superuser=True)
    perm = Permission.objects.get(
        codename="delete_documento",
        content_type__app_label="inventory",
    )
    user.user_permissions.add(perm)
    return user


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestDeleteDocumentoReversionContabilidad:
    def test_delete_anula_documento_ct_no_electronico(
        self, tenant_db_default, empresa_contabilidad
    ):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        user_ctb = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user_ctb)
        documento_ct = _contabilizar_documento(doc)
        doc_id = doc.id
        ct_id = documento_ct.pk

        user_del = _user_delete_documento()
        DocumentoService.delete_documento(user_del, doc_id)

        assert not Documento.objects.filter(pk=doc_id).exists()
        documento_ct = DocumentoCt.objects.get(pk=ct_id)
        assert documento_ct.anulado is True
        assert DocumentoCtAnuladoItem.objects.filter(documento=documento_ct).exists()

    def test_delete_descarta_evento_contabilizar_pendiente(
        self, tenant_db_default, empresa_contabilidad
    ):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        user_ctb = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user_ctb)
        doc.estado_interfaz_contabilidad = EstadoInterfazContabilidadChoices.EN_PROCESO
        doc.save(update_fields=["estado_interfaz_contabilidad"])
        correlation = f"inv-doc-{doc.id}-cerrar"
        evento = EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=correlation,
            stream="erp_events:contabilidad",
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        doc_id = doc.id

        user_del = _user_delete_documento()
        DocumentoService.delete_documento(user_del, doc_id)

        evento.refresh_from_db()
        assert evento.estado == EstadoEventoColaChoices.COMPLETADO
        assert evento.ultimo_error == "documento_origen_eliminado"
        assert not DocumentoCt.objects.filter(documento_inv_origen_id=doc_id).exists()

    def test_delete_admin_electronico_no_enviado_anula_documento_ct(
        self, tenant_db_default, empresa_contabilidad
    ):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        user_ctb = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user_ctb)
        documento_ct = _contabilizar_documento(doc)
        tipo_electronico = TipoDocumentoFactory(
            activo=True,
            es_documento_electronico=True,
        )
        doc.tipo_de_documento = tipo_electronico
        doc.fecha = date(2026, 4, 10)
        doc.save(update_fields=["tipo_de_documento", "fecha"])
        ct_id = documento_ct.pk
        doc_id = doc.id

        user_del = _user_admin_delete()
        DocumentoService.delete_documento(user_del, doc_id)

        documento_ct = DocumentoCt.objects.get(pk=ct_id)
        assert documento_ct.anulado is True
        assert not Documento.objects.filter(pk=doc_id).exists()
