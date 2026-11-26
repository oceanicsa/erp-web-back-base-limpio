"""Pruebas unitarias — GET listado ítems documentos contables (items-documentos-ct)."""

from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.tests.factories import CentroDeCostoFactory, PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtPermissionError
from ewoa.contabilidad.models.documento_ct import DocumentoCt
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


def _error_field(response):
    return response.data["errors"][0]["field"]


def _crear_tercero() -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(
            descripcion="Tipo identificación item list CT"
        )
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TIL{uuid4().hex[:12]}",
        descripcion="Tercero listado item CT",
        activo=True,
    )


def _documento(admin, *, prefijo=None, crear_periodo=True):
    if crear_periodo:
        PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoComprobanteFactory(activo=True)
    return DocumentoCtFactory(
        tipo_comprobante=tipo,
        prefijo=prefijo or f"L{uuid4().hex[:2].upper()}",
        numero_documento=DocumentoCt.objects.count() + 1,
        usuario=admin,
        anio=2024,
        mes=6,
    )


def _cuenta(**kwargs):
    defaults = {
        "cuenta_contable": f"110508{uuid4().hex[:4]}",
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "descripcion": "Cuenta listado items",
        "activo": True,
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


@pytest.mark.django_db
class TestDocumentoCtItemListOk:
    def test_list_documento_valido_200(self, api_client, admin):
        documento = _documento(admin)
        cuenta = _cuenta()
        tercero = _crear_tercero()
        centro = CentroDeCostoFactory(activo=True)
        item = DocumentoCtItemFactory(
            documento=documento,
            cuenta_contable=cuenta,
            tercero=tercero,
            centro_costo=centro,
            numero_item=1,
            valor_movimiento=Decimal("500.50"),
            debito_credito="D",
            tarifa_origen=Decimal("10"),
            valor_tarifa_origen=Decimal("20"),
            base_tarifa_origen=Decimal("30"),
            tarifa_iva_origen=Decimal("5"),
            observaciones="Obs listado",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": documento.id})

        assert response.status_code == 200
        assert response.data["message"] == "Items Documento"
        assert len(response.data["data"]) == 1
        data = response.data["data"][0]
        assert data["id"] == item.id
        assert data["numero_item"] == 1
        assert data["documento"] == documento.id
        assert data["cuenta_contable"] == cuenta.id
        assert data["cuenta_contable_cod"] == cuenta.cuenta_contable
        assert data["cuenta_contable_desc"] == cuenta.descripcion
        assert data["tercero"] == tercero.id
        assert data["tercero_identificacion"] == tercero.identificacion
        assert data["tercero_desc"] == tercero.descripcion
        assert data["centro_costo"] == centro.id
        assert data["centro_costo_desc"] == centro.descripcion
        assert Decimal(str(data["valor_movimiento"])) == Decimal("500.50")
        assert data["debito_credito"] == "D"
        assert Decimal(str(data["tarifa_origen"])) == Decimal("10")
        assert data["observaciones"] == "Obs listado"
        assert "created_at" in data
        assert "updated_at" in data

    def test_documento_un_solo_item(self, api_client, admin):
        documento = _documento(admin)
        DocumentoCtItemFactory(documento=documento, numero_item=1)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": documento.id})

        assert response.status_code == 200
        assert len(response.data["data"]) == 1

    def test_documento_multiples_items(self, api_client, admin):
        documento = _documento(admin)
        DocumentoCtItemFactory(documento=documento, numero_item=1)
        DocumentoCtItemFactory(documento=documento, numero_item=2)
        DocumentoCtItemFactory(documento=documento, numero_item=3)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": documento.id})

        assert response.status_code == 200
        assert len(response.data["data"]) == 3
        numeros = [row["numero_item"] for row in response.data["data"]]
        assert numeros == [1, 2, 3]

    def test_documento_sin_items_lista_vacia(self, api_client, admin):
        documento = _documento(admin)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": documento.id})

        assert response.status_code == 200
        assert response.data["data"] == []

    def test_solo_items_del_documento_consultado(self, api_client, admin):
        doc_a = _documento(admin, prefijo="LA")
        doc_b = _documento(admin, prefijo="LB", crear_periodo=False)
        item_a = DocumentoCtItemFactory(documento=doc_a, numero_item=1)
        DocumentoCtItemFactory(documento=doc_b, numero_item=1)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": doc_a.id})

        assert response.status_code == 200
        assert len(response.data["data"]) == 1
        assert response.data["data"][0]["id"] == item_a.id

    def test_item_sin_tercero_ni_centro(self, api_client, admin):
        documento = _documento(admin)
        DocumentoCtItemFactory(
            documento=documento,
            tercero=None,
            centro_costo=None,
            numero_item=1,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": documento.id})

        assert response.status_code == 200
        data = response.data["data"][0]
        assert data["tercero"] is None
        assert data["tercero_identificacion"] is None
        assert data["centro_costo"] is None
        assert data["centro_costo_desc"] is None


@pytest.mark.django_db
class TestDocumentoCtItemListPaginacion:
    def test_respuesta_incluye_paginacion(self, api_client, admin):
        documento = _documento(admin)
        for n in range(1, 4):
            DocumentoCtItemFactory(documento=documento, numero_item=n)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": documento.id, "page_size": 2})

        assert response.status_code == 200
        assert response.data["message"] == "Items Documento"
        assert len(response.data["data"]) == 2
        assert response.data["count"] == 3
        assert "next" in response.data
        assert "previous" in response.data

    def test_list_documento_anulado_devuelve_items_archivados(self, api_client, admin):
        from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService

        documento = _documento(admin)
        cuenta = _cuenta()
        item = DocumentoCtItemFactory(
            documento=documento,
            cuenta_contable=cuenta,
            numero_item=1,
            valor_movimiento=Decimal("125.75"),
            debito_credito="C",
        )
        item_id = item.id
        DocumentoCtService.anular(user=admin, documento_id=documento.id)
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": documento.id})

        assert response.status_code == 200
        assert len(response.data["data"]) == 1
        data = response.data["data"][0]
        assert data["id"] == item_id
        assert data["numero_item"] == 1
        assert data["cuenta_contable_cod"] == cuenta.cuenta_contable
        assert Decimal(str(data["valor_movimiento"])) == Decimal("125.75")
        assert data["debito_credito"] == "C"


@pytest.mark.django_db
class TestDocumentoCtItemListErrores:
    def test_sin_permiso_ver(self, api_client):
        documento = DocumentoCtFactory()
        user = UserFactory()
        api_client.force_authenticate(user=user)

        response = api_client.get(URL, {"documento": documento.id})

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"

    def test_sin_permiso_servicio(self, admin):
        documento = _documento(admin)
        user = UserFactory()
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtItemService.consultar(
                user=user, query_params={"documento": documento.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"

    def test_sin_documento(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL)

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == "documento"

    def test_documento_formato_invalido(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": "abc"})

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == "documento"

    def test_documento_no_existe(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {"documento": 999999})

        assert response.status_code == 404
        assert _error_code(response) == "DOCCT_003"
