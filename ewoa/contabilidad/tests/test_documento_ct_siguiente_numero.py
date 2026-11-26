"""Peek de siguiente número en documentos CT (nota contable)."""

import pytest

from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory


@pytest.mark.django_db
def test_documento_ct_peek_siguiente_numero_sin_incrementar(admin):
    tipo = TipoComprobanteFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="NC")
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo, bodega=bodega, consecutivo=15
    )

    n1 = DocumentoCtService.obtener_numero_sugerido(
        admin, tipo_comprobante_id=tipo.id, bodega_id=bodega.id
    )
    n2 = DocumentoCtService.obtener_numero_sugerido(
        admin, tipo_comprobante_id=tipo.id, bodega_id=bodega.id
    )

    assert n1 == 15
    assert n2 == 15


@pytest.mark.django_db
def test_documento_ct_peek_sin_fila_retorna_uno(admin):
    tipo = TipoComprobanteFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="XX")

    n = DocumentoCtService.obtener_numero_sugerido(
        admin, tipo_comprobante_id=tipo.id, bodega_id=bodega.id
    )
    assert n == 1


@pytest.mark.django_db
def test_documento_ct_peek_legacy_cero_retorna_uno(admin):
    tipo = TipoComprobanteFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="Z0")
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo, bodega=bodega, consecutivo=0
    )

    n = DocumentoCtService.obtener_numero_sugerido(
        admin, tipo_comprobante_id=tipo.id, bodega_id=bodega.id
    )
    assert n == 1


@pytest.mark.django_db
def test_documento_ct_peek_respeta_docs_existentes_sin_fila(admin):
    """Sin fila de consecutivo pero con docs → sugiere max(docs)+1, no 1."""
    tipo = TipoComprobanteFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="P1")
    DocumentoCtFactory(
        tipo_comprobante=tipo, prefijo=bodega.prefijo, numero_documento=1
    )
    DocumentoCtFactory(
        tipo_comprobante=tipo, prefijo=bodega.prefijo, numero_documento=3
    )

    n = DocumentoCtService.obtener_numero_sugerido(
        admin, tipo_comprobante_id=tipo.id, bodega_id=bodega.id
    )
    assert n == 4


@pytest.mark.django_db
def test_documento_ct_peek_tabla_atrasada_vs_docs(admin):
    """Tabla en 1 pero ya hay docs hasta 5 → sugiere 6."""
    tipo = TipoComprobanteFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="P2")
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo, bodega=bodega, consecutivo=1
    )
    DocumentoCtFactory(
        tipo_comprobante=tipo, prefijo=bodega.prefijo, numero_documento=5
    )

    n = DocumentoCtService.obtener_numero_sugerido(
        admin, tipo_comprobante_id=tipo.id, bodega_id=bodega.id
    )
    assert n == 6


@pytest.mark.django_db
def test_documento_ct_siguiente_numero_api(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="B1")
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo, bodega=bodega, consecutivo=8
    )

    response = api_client.get(
        "/api/contabilidad/documentos-ct/siguiente-numero/",
        {"tipo_comprobante": tipo.id, "bodega": bodega.id},
    )

    assert response.status_code == 200
    assert response.data["data"]["numero"] == 8
    assert (
        TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        ).consecutivo
        == 8
    )
