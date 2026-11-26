"""Filtro clase_documento en listado de documentos-inv."""

from uuid import uuid4

import pytest

from ewoa.inventory.api.filters import DocumentoFilter
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory


@pytest.mark.django_db
def test_filtro_clase_documento_excluye_otras_clases():
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"FV{uuid4().hex[:8].upper()}",
    )
    tipo_fc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        codigo=f"FC{uuid4().hex[:8].upper()}",
    )
    fv = DocumentoFactory(tipo_de_documento=tipo_fv, prefijo="01", numero_documento=66)
    DocumentoFactory(tipo_de_documento=tipo_fc, prefijo="01", numero_documento=66)

    filtrado = DocumentoFilter(
        data={"clase_documento": "1", "search": "66"},
        queryset=Documento.objects.all(),
    )
    ids = list(filtrado.qs.values_list("id", flat=True))
    assert ids == [fv.id]


@pytest.mark.django_db
def test_filtro_search_prefijo_numero():
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"FV{uuid4().hex[:8].upper()}",
    )
    fv = DocumentoFactory(tipo_de_documento=tipo_fv, prefijo="SN", numero_documento=450)
    DocumentoFactory(tipo_de_documento=tipo_fv, prefijo="SN", numero_documento=451)

    filtrado = DocumentoFilter(
        data={"clase_documento": "1", "search": "SN-450"},
        queryset=Documento.objects.all(),
    )
    ids = list(filtrado.qs.values_list("id", flat=True))
    assert ids == [fv.id]


@pytest.mark.django_db
def test_filtro_search_numero_parcial_prefijo():
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"FV{uuid4().hex[:8].upper()}",
    )
    doc_8 = DocumentoFactory(
        tipo_de_documento=tipo_fv, prefijo="01", numero_documento=8
    )
    doc_80 = DocumentoFactory(
        tipo_de_documento=tipo_fv, prefijo="01", numero_documento=80
    )
    doc_81 = DocumentoFactory(
        tipo_de_documento=tipo_fv, prefijo="01", numero_documento=81
    )
    DocumentoFactory(tipo_de_documento=tipo_fv, prefijo="01", numero_documento=18)

    filtrado = DocumentoFilter(
        data={"clase_documento": "1", "search": "8"},
        queryset=Documento.objects.all(),
    )
    ids = set(filtrado.qs.values_list("id", flat=True))
    assert ids == {doc_8.id, doc_80.id, doc_81.id}


@pytest.mark.django_db
def test_filtro_search_prefijo_numero_parcial():
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"FV{uuid4().hex[:8].upper()}",
    )
    doc_8 = DocumentoFactory(
        tipo_de_documento=tipo_fv, prefijo="01", numero_documento=8
    )
    doc_80 = DocumentoFactory(
        tipo_de_documento=tipo_fv, prefijo="01", numero_documento=80
    )
    DocumentoFactory(tipo_de_documento=tipo_fv, prefijo="02", numero_documento=80)

    filtrado = DocumentoFilter(
        data={"clase_documento": "1", "search": "01-8"},
        queryset=Documento.objects.all(),
    )
    ids = set(filtrado.qs.values_list("id", flat=True))
    assert ids == {doc_8.id, doc_80.id}


@pytest.mark.django_db
def test_filtro_search_prefijo_parcial():
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"FV{uuid4().hex[:8].upper()}",
    )
    fv = DocumentoFactory(tipo_de_documento=tipo_fv, prefijo="SN", numero_documento=450)
    DocumentoFactory(tipo_de_documento=tipo_fv, prefijo="AB", numero_documento=450)

    filtrado = DocumentoFilter(
        data={"clase_documento": "1", "search": "SN"},
        queryset=Documento.objects.all(),
    )
    ids = list(filtrado.qs.values_list("id", flat=True))
    assert ids == [fv.id]
