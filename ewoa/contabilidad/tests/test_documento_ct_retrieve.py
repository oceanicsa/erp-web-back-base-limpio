"""Pruebas unitarias — GET {id} documentos contables (documentos-ct)."""

import pytest

from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, TipoComprobanteFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/documentos-ct/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
class TestDocumentoCtRetrieveOk:
    def test_retrieve_documento_existente_200(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True, descripcion="Comprobante prueba")
        documento = DocumentoCtFactory(
            tipo_comprobante=tipo,
            prefijo="RV1",
            numero_documento=10,
            anio=2024,
            mes=6,
            dia=20,
            fecha_texto="2024-06-20",
            usuario=admin,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}{documento.id}/")

        assert response.status_code == 200
        assert response.data["message"] == "Documento contable"
        assert response.data["data"]["id"] == documento.id

    def test_retrieve_retorna_cabecera_completa(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True, descripcion="Nota contable")
        documento = DocumentoCtFactory(
            tipo_comprobante=tipo,
            prefijo="RV2",
            numero_documento=25,
            anio=2024,
            mes=13,
            dia=31,
            fecha_texto="2024-13-31",
            documento_externo="EXT-001",
            observaciones="Observación prueba",
            anulado=False,
            usuario=admin,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}{documento.id}/")

        assert response.status_code == 200
        data = response.data["data"]
        assert data["tipo_comprobante"] == tipo.id
        assert data["tipo_de_documento_desc"] == "Nota contable"
        assert data["prefijo"] == "RV2"
        assert data["numero_documento"] == 25
        assert data["anio"] == 2024
        assert data["mes"] == 13
        assert data["dia"] == 31
        assert data["fecha_texto"] == "2024-13-31"
        assert data["documento_externo"] == "EXT-001"
        assert data["observaciones"] == "Observación prueba"
        assert data["anulado"] is False
        assert "estado_edicion" in data
        assert "estado_edicion_desc" in data
        assert data["usuario_desc"] == admin.username
        assert "esta_descuadrado" in data
        assert "created_at" in data
        assert "updated_at" in data


@pytest.mark.django_db
class TestDocumentoCtRetrieveErrores:
    def test_documento_no_existe_docct_003(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}999999/")

        assert response.status_code == 404
        assert _error_code(response) == "DOCCT_003"

    def test_sin_permiso_docct_001(self, api_client):
        documento = DocumentoCtFactory()
        user = UserFactory()
        api_client.force_authenticate(user=user)

        response = api_client.get(f"{URL}{documento.id}/")

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"

    def test_sin_permiso_servicio(self):
        documento = DocumentoCtFactory()
        user = UserFactory()
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtService.obtener(user=user, documento_id=documento.id)
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"

    def test_documento_inexistente_servicio(self, admin):
        with pytest.raises(DocumentoCtNoEncontradoError) as exc:
            DocumentoCtService.obtener(user=admin, documento_id=999999)
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_003"
