"""Validación de sección KDS al comandar documento."""

import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.tests.factories import DocumentoFactory, DocumentoItemFactory
from ewoa.pos.errors.errores_documento_comanda import DocumentoComandaValidacionError
from ewoa.pos.services.documento_comanda_services import DocumentoComandaService
from ewoa.users.tests.factories import UserFactory


def _usuario_comanda():
    user = UserFactory()
    for codename in (
        "view_documento",
        "add_poskdsiteminfo",
        "add_documentokds",
    ):
        user.user_permissions.add(Permission.objects.get(codename=codename))
    user.save()
    return user


@pytest.mark.django_db
def test_comanda_kds_rechaza_producto_sin_seccion():
    user = _usuario_comanda()
    documento = DocumentoFactory()
    item = DocumentoItemFactory(documento=documento, numero_item=1)

    with pytest.raises(DocumentoComandaValidacionError) as exc_info:
        DocumentoComandaService.ejecutar_comanda(user, documento.id, {})

    detail = exc_info.value.detail
    assert "omitidos" in detail
    assert detail["omitidos"][0]["motivo"] == "grupo_sin_seccion_kds"
    assert detail["omitidos"][0]["producto_desc"] == item.producto.descripcion
