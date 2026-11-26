"""Pruebas — cerrar_edicion y abrir_edicion en documentos contables."""

from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, DocumentoCtItemFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/documentos-ct/"


def _url_cerrar(documento_id: int) -> str:
    return f"{URL}{documento_id}/cerrar_edicion/"


def _url_abrir(documento_id: int) -> str:
    return f"{URL}{documento_id}/abrir_edicion/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _entorno_documento(usuario, *, anio=2024, mes=6, **kwargs):
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    return DocumentoCtFactory(usuario=usuario, anio=anio, mes=mes, **kwargs)


def _documento_cuadrado(usuario, **kwargs):
    documento = _entorno_documento(usuario, **kwargs)
    DocumentoCtItemFactory(documento=documento)
    DocumentoCt.objects.filter(pk=documento.pk).update(
        total_debitos=Decimal("100"),
        total_creditos=Decimal("100"),
    )
    documento.refresh_from_db()
    return documento


@pytest.mark.django_db
class TestCerrarEdicion:
    def test_cerrar_edicion_exitoso(self, api_client, admin):
        documento = _documento_cuadrado(admin)
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_cerrar(documento.id))

        assert response.status_code == 200
        assert response.data["message"] == "Edición del documento cerrada exitosamente"
        assert (
            response.data["data"]["estado_edicion"]
            == EstadoEdicionDocumentoCtChoices.CERRADO
        )
        documento.refresh_from_db()
        assert documento.esta_cerrado()

    def test_cerrar_edicion_sin_items(self, api_client, admin):
        documento = _entorno_documento(admin)
        DocumentoCt.objects.filter(pk=documento.pk).update(
            total_debitos=Decimal("0"),
            total_creditos=Decimal("0"),
        )
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_cerrar(documento.id))

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_007"

    def test_cerrar_edicion_descuadrado(self, api_client, admin):
        documento = _documento_cuadrado(admin)
        DocumentoCt.objects.filter(pk=documento.pk).update(
            total_creditos=Decimal("50"),
        )
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_cerrar(documento.id))

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_009"

    def test_cerrar_edicion_ya_cerrado(self, api_client, admin):
        documento = _documento_cuadrado(
            admin,
            estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_cerrar(documento.id))

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_008"

    def test_cerrar_edicion_documento_anulado(self, api_client, admin):
        documento = _documento_cuadrado(admin, anulado=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_cerrar(documento.id))

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_010"


@pytest.mark.django_db
class TestAbrirEdicion:
    def test_abrir_edicion_exitoso(self, api_client, admin):
        documento = _documento_cuadrado(
            admin,
            estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_abrir(documento.id))

        assert response.status_code == 200
        assert response.data["message"] == "Edición del documento abierta exitosamente"
        assert (
            response.data["data"]["estado_edicion"]
            == EstadoEdicionDocumentoCtChoices.EN_EDICION
        )

    def test_abrir_edicion_ya_abierto(self, api_client, admin):
        documento = _documento_cuadrado(admin)
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_abrir(documento.id))

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_005"

    def test_abrir_edicion_documento_anulado(self, api_client, admin):
        documento = _documento_cuadrado(
            admin,
            anulado=True,
            estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.post(_url_abrir(documento.id))

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_010"

    def test_abrir_edicion_servicio(self, admin):
        documento = _documento_cuadrado(
            admin,
            estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
        )
        resultado = DocumentoCtService.abrir_edicion(admin, documento.id)
        assert resultado.en_estado_edicion()

    def test_abrir_edicion_sin_permiso(self):
        user = UserFactory()
        documento = _documento_cuadrado(
            user,
            estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
        )
        from ewoa.contabilidad.errors.errores_documento_ct import (
            DocumentoCtPermissionError,
        )

        with pytest.raises(DocumentoCtPermissionError):
            DocumentoCtService.abrir_edicion(user, documento.id)
