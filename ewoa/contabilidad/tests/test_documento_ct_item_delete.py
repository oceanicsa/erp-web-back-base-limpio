"""Pruebas unitarias — DELETE ítems documentos contables (items-documentos-ct)."""

from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from ewoa.audit.models import LogEntry
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
)
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/items-documentos-ct/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _documento_editable(admin, *, anio=2024, mes=6, crear_periodo=True, **kwargs):
    if crear_periodo:
        PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoComprobanteFactory(activo=True)
    defaults = {
        "tipo_comprobante": tipo,
        "prefijo": f"D{uuid4().hex[:2].upper()}",
        "numero_documento": DocumentoCt.objects.count() + 1,
        "usuario": admin,
        "anio": anio,
        "mes": mes,
        "anulado": False,
        "estado_edicion": EstadoEdicionDocumentoCtChoices.EN_EDICION,
    }
    defaults.update(kwargs)
    return DocumentoCtFactory(**defaults)


def _cuenta_movimiento():
    return PlanDeCuentasFactory(
        cuenta_contable=f"110507{uuid4().hex[:4]}",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )


def _crear_item(admin, documento=None, *, numero_item=1):
    documento = documento or _documento_editable(admin)
    return DocumentoCtItemFactory(
        documento=documento,
        cuenta_contable=_cuenta_movimiento(),
        numero_item=numero_item,
        valor_movimiento=Decimal("100"),
        debito_credito="D",
    )


@pytest.mark.django_db
class TestDocumentoCtItemDeleteOk:
    def test_eliminacion_exitosa_200(self, api_client, admin):
        item = _crear_item(admin)
        item_id = item.id
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item_id}/")

        assert response.status_code == 200
        assert response.data["message"] == "Item eliminado exitosamente"
        assert response.data["data"]["id"] == item_id
        assert not DocumentoCtItem.objects.filter(pk=item_id).exists()

    def test_documento_en_edicion_permite_eliminacion(self, api_client, admin):
        item = _crear_item(admin)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 200

    def test_periodo_abierto_permite_eliminacion(self, api_client, admin):
        item = _crear_item(admin)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 200

    def test_elimina_solo_item_solicitado(self, api_client, admin):
        documento = _documento_editable(admin)
        item1 = _crear_item(admin, documento, numero_item=1)
        item2 = _crear_item(admin, documento, numero_item=2)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item1.id}/")

        assert response.status_code == 200
        assert not DocumentoCtItem.objects.filter(pk=item1.id).exists()
        assert DocumentoCtItem.objects.filter(pk=item2.id).exists()

    def test_eliminacion_fisica_no_recuperable(self, api_client, admin):
        item = _crear_item(admin)
        item_id = item.id
        api_client.force_authenticate(user=admin)

        api_client.delete(f"{URL}{item_id}/")

        assert DocumentoCtItem.objects.filter(pk=item_id).count() == 0
        assert (
            DocumentoCtItem.objects.select_related("cuenta_contable")
            .filter(pk=item_id)
            .first()
            is None
        )

    @pytest.mark.auditlog
    def test_registra_log_auditoria(self, api_client, admin):
        item = _crear_item(admin)
        api_client.force_authenticate(user=admin)
        before = LogEntry.objects.count()

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 200
        assert LogEntry.objects.count() == before + 1


@pytest.mark.django_db
class TestDocumentoCtItemDeletePermiso:
    def test_sin_permiso_eliminar(self, api_client):
        item = _crear_item(UserFactory())
        user = UserFactory()
        api_client.force_authenticate(user=user)

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"
        assert DocumentoCtItem.objects.filter(pk=item.id).exists()

    def test_sin_permiso_servicio(self, admin):
        item = _crear_item(admin)
        user = UserFactory()
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtItemService.eliminar(user, item.id)
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"


@pytest.mark.django_db
class TestDocumentoCtItemDeleteDocumento:
    @patch(
        "ewoa.contabilidad.services.documento_ct_service.DocumentoCtService.obtener_editable"
    )
    def test_documento_no_existe(self, mock_editable, api_client, admin):
        mock_editable.side_effect = DocumentoCtNoEncontradoError()
        item = _crear_item(admin)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 404
        assert _error_code(response) == "DOCCT_003"
        assert DocumentoCtItem.objects.filter(pk=item.id).exists()

    def test_documento_cerrado(self, api_client, admin):
        documento = _documento_editable(
            admin, estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO
        )
        item = _crear_item(admin, documento)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_008"
        assert DocumentoCtItem.objects.filter(pk=item.id).exists()

    def test_documento_anulado(self, api_client, admin):
        documento = _documento_editable(admin, anulado=True)
        item = _crear_item(admin, documento)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_010"
        assert DocumentoCtItem.objects.filter(pk=item.id).exists()


@pytest.mark.django_db
class TestDocumentoCtItemDeletePeriodo:
    def test_periodo_cerrado(self, api_client, admin):
        PeriodoFactory(anio=2024, mes=10, estado=EstadoPeriodoChoices.CERRADO)
        documento = _documento_editable(admin, mes=10, crear_periodo=False)
        item = _crear_item(admin, documento)
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}{item.id}/")

        assert response.status_code == 400
        assert _error_code(response) == "PER_007"
        assert DocumentoCtItem.objects.filter(pk=item.id).exists()


@pytest.mark.django_db
class TestDocumentoCtItemDeleteItem:
    def test_item_no_existe(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.delete(f"{URL}999999/")

        assert response.status_code == 404
        assert _error_code(response) == "ITEMDCT_003"
