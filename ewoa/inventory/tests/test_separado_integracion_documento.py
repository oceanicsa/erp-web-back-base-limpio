"""Tests integración — cerrar edición y anular con separados."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.constants.separado_constants import (
    MotivoLiberacionCompromisoChoices,
)
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoSeparadoChoices,
)
from ewoa.inventory.models.separado import DocumentoInventarioCompromiso
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.separado_documento_service import (
    SeparadoDocumentoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
)
from ewoa.inventory.tests.separado_test_utils import (
    ESTADO_COMPROMISO_ACTIVO,
    ESTADO_COMPROMISO_LIBERADO,
    desactivar_validacion_existencias,
    saldo_fisico,
    tipo_separado,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _user_perms():
    user = UserFactory()
    for codename in (
        "view_documento",
        "change_documento",
        "delete_documento",
        "add_documento",
    ):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="inventory",
            content_type__model="documento",
        )
        user.user_permissions.add(perm)
    return user


def test_cerrar_edicion_inicializa_estado_y_compromete(admin):
    user = _user_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = tipo_separado()
    tercero = TerceroFactory()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        fecha=date(2026, 5, 10),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        tot_gran_total=Decimal("5000"),
    )
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "20")
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("2"),
        precio_unitario=Decimal("2500"),
    )
    desactivar_validacion_existencias()

    DocumentoService.cerrar_edicion(user, doc.id)
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.ACTIVO
    compromiso = DocumentoInventarioCompromiso.objects.get(documento_id=doc.id)
    assert compromiso.estado == ESTADO_COMPROMISO_ACTIVO


def test_anular_separado_cancela_y_libera_compromiso(admin):
    user = _user_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = tipo_separado()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2026, 5, 10),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_separado=EstadoSeparadoChoices.ACTIVO,
    )
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    item = DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("1"),
    )
    DocumentoInventarioCompromiso.objects.create(
        documento=doc,
        documento_item=item,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("1"),
        estado=ESTADO_COMPROMISO_ACTIVO,
    )

    DocumentoService.anular_documento(user, doc.id)
    doc.refresh_from_db()
    assert doc.anulado is True
    assert doc.estado_separado == EstadoSeparadoChoices.CANCELADO
    compromiso = DocumentoInventarioCompromiso.objects.get(documento_item_id=item.id)
    assert compromiso.estado == ESTADO_COMPROMISO_LIBERADO
    assert compromiso.motivo_liberacion == MotivoLiberacionCompromisoChoices.ANULACION


def test_marcar_cancelado_no_op_si_ya_facturado():
    tipo = tipo_separado()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        estado_separado=EstadoSeparadoChoices.FACTURADO,
    )
    SeparadoDocumentoService.marcar_cancelado_por_anulacion(doc)
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.FACTURADO
