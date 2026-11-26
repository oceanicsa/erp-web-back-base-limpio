"""Eliminación física de documentos de inventario."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoPago,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _user_con_delete_documento():
    from django.contrib.auth import get_user_model

    user = UserFactory()
    perm = Permission.objects.get(
        codename="delete_documento",
        content_type__app_label="inventory",
        content_type__model="documento",
    )
    user.user_permissions.add(perm)
    return get_user_model().objects.get(pk=user.pk)


@pytest.mark.django_db
def test_delete_documento_elimina_pagos_asociados():
    """Un documento pagado debe poder eliminarse junto con sus DocumentoPago."""
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
    forma_pago = FormaDePagoFactory(activo=True)
    user = _user_con_delete_documento()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=TerceroFactory(activo=True),
        forma_de_pago=forma_pago,
        fecha=date(2026, 4, 5),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.PAGADO,
        tot_gran_total=Decimal("100.00"),
        anulado=False,
    )
    DocumentoPago.objects.create(
        documento=doc,
        forma_pago=forma_pago,
        valor_pago=Decimal("100.00"),
        usuario=user,
    )
    doc_id = doc.id

    result = DocumentoService.delete_documento(user, doc_id)

    assert result["message"] == "Documento eliminado exitosamente"
    assert not Documento.objects.filter(id=doc_id).exists()
    assert not DocumentoPago.objects.filter(documento_id=doc_id).exists()
