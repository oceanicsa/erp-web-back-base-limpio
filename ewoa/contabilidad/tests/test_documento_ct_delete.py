"""Pruebas unitarias — DELETE documentos contables (documentos-ct)."""

import pytest

from ewoa.audit.models import LogEntry
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtPermissionError
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, TipoComprobanteFactory
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/documentos-ct/"


def _entorno_base(*, anio=2024, mes=6, prefijo="B01"):
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo=prefijo)
    tipo = TipoComprobanteFactory(activo=True)
    return bodega, tipo


def _crear_documento(admin, bodega, tipo, **overrides):
    defaults = {
        "tipo_comprobante": tipo,
        "prefijo": bodega.prefijo,
        "usuario": admin,
        "anio": 2024,
        "mes": 6,
        "anulado": False,
    }
    defaults.update(overrides)
    return DocumentoCtFactory(**defaults)


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
class TestDocumentoCtDeleteOk:
    def test_delete_documento_valido_200(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento(admin, bodega, tipo)
        doc_id = documento.id
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{doc_id}/")

        assert response.status_code == 200
        assert response.data["message"] == "Documento eliminado exitosamente"
        assert response.data["data"]["id"] == doc_id
        assert not DocumentoCt.objects.filter(pk=doc_id).exists()

    def test_delete_documento_anulado_permitido(self, api_client, admin):
        """El spec no exige modo edición; solo periodo abierto y documento existente."""
        bodega, tipo = _entorno_base(prefijo="B60")
        documento = _crear_documento(admin, bodega, tipo, anulado=True)
        doc_id = documento.id
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{doc_id}/")

        assert response.status_code == 200
        assert not DocumentoCt.objects.filter(pk=doc_id).exists()


@pytest.mark.django_db
class TestDocumentoCtDeleteErrores:
    def test_documento_no_existe(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}999999/")

        assert response.status_code == 404
        assert _error_code(response) == "DOCCT_003"

    def test_sin_permiso_api(self, api_client):
        bodega, tipo = _entorno_base(prefijo="B61")
        user = UserFactory()
        documento = _crear_documento(user, bodega, tipo)
        api_client.force_authenticate(user=user)

        response = api_client.delete(f"{URL}{documento.id}/")

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"
        assert DocumentoCt.objects.filter(pk=documento.id).exists()

    def test_sin_permiso_servicio(self, admin):
        bodega, tipo = _entorno_base(prefijo="B62")
        user = UserFactory()
        documento = _crear_documento(admin, bodega, tipo)
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtService.eliminar(user, documento)
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"


@pytest.mark.django_db
class TestDocumentoCtDeletePeriodo:
    def test_periodo_no_existe(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B63")
        documento = _crear_documento(admin, bodega, tipo, anio=2025, mes=9)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{documento.id}/")

        assert response.status_code == 404
        assert _error_code(response) == "PER_003"
        assert DocumentoCt.objects.filter(pk=documento.id).exists()

    def test_periodo_cerrado(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B64")
        PeriodoFactory(anio=2024, mes=8, estado=EstadoPeriodoChoices.CERRADO)
        documento = _crear_documento(admin, bodega, tipo, anio=2024, mes=8)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{documento.id}/")

        assert response.status_code == 400
        assert _error_code(response) == "PER_007"
        assert DocumentoCt.objects.filter(pk=documento.id).exists()

    def test_periodo_abierto_elimina(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B65")
        documento = _crear_documento(admin, bodega, tipo)
        doc_id = documento.id
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{doc_id}/")

        assert response.status_code == 200
        assert not DocumentoCt.objects.filter(pk=doc_id).exists()


@pytest.mark.django_db
class TestDocumentoCtDeleteAuditoria:
    @pytest.mark.auditlog
    def test_genera_log_auditoria(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B66")
        documento = _crear_documento(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)
        before = LogEntry.objects.get_for_model(DocumentoCt).count()

        response = api_client.delete(f"{URL}{documento.id}/")

        assert response.status_code == 200
        after = LogEntry.objects.get_for_model(DocumentoCt).count()
        assert after == before + 1

    def test_respuesta_incluye_datos_documento(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B67")
        documento = _crear_documento(admin, bodega, tipo, dia=22)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{documento.id}/")

        assert response.status_code == 200
        for campo in (
            "id",
            "tipo_comprobante",
            "prefijo",
            "numero_documento",
            "anio",
            "mes",
            "dia",
            "fecha_texto",
            "estado_edicion",
            "anulado",
            "created_at",
            "updated_at",
        ):
            assert campo in response.data["data"]
