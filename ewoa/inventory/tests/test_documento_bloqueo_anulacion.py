"""Reglas de bloqueo para anulación de documentos."""

from datetime import date

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.errors.errores_documento import DocumentoPermissionError
from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory
from ewoa.users.tests.factories import UserFactory


def _grant(user, app_label, model, codename):
    ct = ContentType.objects.get(app_label=app_label, model=model)
    perm = Permission.objects.get(content_type=ct, codename=codename)
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_mensaje_bloqueo_anulacion_documento_electronico():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(es_documento_electronico=True, activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo, fecha=date(2026, 4, 10), anulado=False
    )

    msg = DocumentoService.mensaje_bloqueo_anulacion(doc)

    assert msg == "No se puede anular un documento electrónico."


@pytest.mark.django_db
def test_mensaje_bloqueo_anulacion_permitido():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(es_documento_electronico=False, activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo, fecha=date(2026, 4, 10), anulado=False
    )

    assert DocumentoService.mensaje_bloqueo_anulacion(doc) is None


@pytest.mark.django_db
def test_mensaje_bloqueo_anulacion_sin_permiso_delete():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(es_documento_electronico=False, activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo, fecha=date(2026, 4, 10), anulado=False
    )
    user = UserFactory()
    _grant(user, "inventory", "documento", "change_documento")

    msg = DocumentoService.mensaje_bloqueo_anulacion(doc, user=user)

    assert msg == "No tiene permiso para anular documentos."


@pytest.mark.django_db
def test_anular_documento_rechaza_sin_permiso_delete():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(es_documento_electronico=False, activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo, fecha=date(2026, 4, 10), anulado=False
    )
    user = UserFactory()
    _grant(user, "inventory", "documento", "change_documento")

    with pytest.raises(DocumentoPermissionError):
        DocumentoService.anular_documento(user, doc.id)


@pytest.mark.django_db
def test_serializar_documento_incluye_puede_anular():
    from ewoa.pos.services.facturas_detalladas_pos_service import (
        FacturasDetalladasPosService,
    )

    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(es_documento_electronico=True, activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo, fecha=date(2026, 4, 10), anulado=False
    )

    payload = FacturasDetalladasPosService._serializar_documento(doc, bodega_id=1)

    assert payload["es_documento_electronico"] is True
    assert payload["puede_anular"] is False
    assert "electrónico" in payload["motivo_no_anulable"].lower()


@pytest.mark.django_db
def test_serializar_documento_incluye_estado_pago_multiple():
    from ewoa.pos.services.facturas_detalladas_pos_service import (
        FacturasDetalladasPosService,
    )

    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2026, 4, 10),
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
    )

    payload = FacturasDetalladasPosService._serializar_documento(doc, bodega_id=1)

    assert payload["cab_req_forma_pago"] == CabReqFormaPagoChoices.SI_MULTIPLE
    assert payload["requiere_pago_multiple"] is True
    assert payload["estado_pago"] == EstadoPagoChoices.SIN_PAGAR
    assert payload["estado_pago_desc"] == "Sin pagar"
