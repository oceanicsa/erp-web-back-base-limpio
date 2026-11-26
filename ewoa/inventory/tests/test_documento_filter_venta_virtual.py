"""
Filtro venta_virtual / origen en listado documentos.
"""

import pytest

from ewoa.facturacion_qr.constants import ORIGEN_TIENDA_VIRTUAL
from ewoa.inventory.api.filters import DocumentoFilter
from ewoa.inventory.models.documentos import Documento, OrigenChoices
from ewoa.inventory.tests.factories import DocumentoFactory


@pytest.mark.django_db
def test_filtro_venta_virtual_true():
    tv = DocumentoFactory(origen=OrigenChoices.TIENDA_VIRTUAL)
    DocumentoFactory(origen=OrigenChoices.DIGITADO)

    filtrado = DocumentoFilter(
        data={"venta_virtual": "true"},
        queryset=Documento.objects.all(),
    )
    ids = list(filtrado.qs.values_list("id", flat=True))
    assert ids == [tv.id]


@pytest.mark.django_db
def test_filtro_origen_numero():
    tv = DocumentoFactory(origen=OrigenChoices.TIENDA_VIRTUAL)
    DocumentoFactory(origen=OrigenChoices.DIGITADO)

    filtrado = DocumentoFilter(
        data={"origen": str(ORIGEN_TIENDA_VIRTUAL)},
        queryset=Documento.objects.all(),
    )
    ids = list(filtrado.qs.values_list("id", flat=True))
    assert ids == [tv.id]
