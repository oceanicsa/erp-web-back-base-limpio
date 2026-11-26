"""
Reglas de bloqueo para eliminación de ítems de documento.
"""

from datetime import date

import pytest
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemEliminacionRestringidaError,
    DocumentoItemPermissionError,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    TipoDocumentoFactory,
)
from ewoa.users.services.user_role_service import (
    ROLE_GROUP_NAMES,
    UserRoleType,
    ensure_default_role_groups,
)
from ewoa.users.tests.factories import UserFactory


def _grant(user, app_label, model, codename):
    ct = ContentType.objects.get(app_label=app_label, model=model)
    perm = Permission.objects.get(content_type=ct, codename=codename)
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_delete_item_rechaza_sin_permiso_delete():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(activo=True)
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 4, 10))
    item = DocumentoItemFactory(documento=doc, numero_item=1)
    user = UserFactory()
    _grant(user, "inventory", "documentoitem", "change_documentoitem")

    with pytest.raises(DocumentoItemPermissionError):
        DocumentoItemService.delete_item(user, item.id)


@pytest.mark.django_db
def test_grupo_estandar_incluye_delete_documentoitem():
    ensure_default_role_groups()

    ct = ContentType.objects.get(app_label="inventory", model="documentoitem")
    perm = Permission.objects.get(content_type=ct, codename="delete_documentoitem")
    estandar = Group.objects.get(name=ROLE_GROUP_NAMES[UserRoleType.ESTANDAR])

    assert estandar.permissions.filter(pk=perm.pk).exists()


@pytest.mark.django_db
def test_delete_item_rechaza_si_limita_borrar_productos():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        activo=True, clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 4, 10))
    item = DocumentoItemFactory(documento=doc, numero_item=1)
    user = UserFactory(limitar_borrar_productos_facturas=True)
    _grant(user, "inventory", "documentoitem", "delete_documentoitem")

    with pytest.raises(DocumentoItemEliminacionRestringidaError):
        DocumentoItemService.delete_item(user, item.id)


@pytest.mark.django_db
def test_delete_permiso_ok_si_no_limita_borrar_productos():
    user = UserFactory(limitar_borrar_productos_facturas=False)
    _grant(user, "inventory", "documentoitem", "delete_documentoitem")

    DocumentoItemService.validate_permissions(user, "delete")


@pytest.mark.django_db
def test_delete_item_permite_si_limita_borrar_pero_clase_no_fv():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(activo=True, clase_documento=10)
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 4, 10))
    item = DocumentoItemFactory(documento=doc, numero_item=1)
    user = UserFactory(limitar_borrar_productos_facturas=True)
    _grant(user, "inventory", "documentoitem", "delete_documentoitem")

    DocumentoItemService.validate_permissions(user, "delete")
    assert item.id
