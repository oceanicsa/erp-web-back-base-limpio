"""Pruebas unitarias — GET {id} ítems documentos contables (items-documentos-ct)."""

from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import CentroDeCostoFactory, PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtItemNoEncontradoError,
    DocumentoCtPermissionError,
)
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


def _documento(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoComprobanteFactory(activo=True)
    return DocumentoCtFactory(
        tipo_comprobante=tipo,
        prefijo=f"R{uuid4().hex[:2].upper()}",
        numero_documento=DocumentoCt.objects.count() + 1,
        usuario=admin,
        anio=2024,
        mes=6,
    )


def _cuenta(**kwargs):
    defaults = {
        "cuenta_contable": f"110509{uuid4().hex[:4]}",
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "descripcion": "Cuenta retrieve item",
        "activo": True,
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


@pytest.mark.django_db
class TestDocumentoCtItemRetrieveOk:
    def test_retrieve_item_existente_200(self, api_client, admin):
        documento = _documento(admin)
        cuenta = _cuenta()
        item = DocumentoCtItemFactory(
            documento=documento,
            cuenta_contable=cuenta,
            numero_item=3,
            valor_movimiento=Decimal("99.99"),
            debito_credito="C",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}{item.id}/")

        assert response.status_code == 200
        assert response.data["message"] == "Item Documento"
        assert isinstance(response.data["data"], dict)
        assert response.data["data"]["id"] == item.id

    def test_retorna_campos_basicos(self, api_client, admin):
        documento = _documento(admin)
        item = DocumentoCtItemFactory(
            documento=documento,
            cuenta_contable=_cuenta(),
            numero_item=7,
            valor_movimiento=Decimal("1234.5"),
            debito_credito="D",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}{item.id}/")

        data = response.data["data"]
        assert data["numero_item"] == 7
        assert data["documento"] == documento.id
        assert Decimal(str(data["valor_movimiento"])) == Decimal("1234.5")
        assert data["debito_credito"] == "D"

    def test_retorna_cuenta_tercero_centro(self, api_client, admin):
        from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion

        documento = _documento(admin)
        cuenta = _cuenta()
        tipo_id = TipoDeIdentificacion.objects.first()
        if tipo_id is None:
            tipo_id = TipoDeIdentificacion.objects.create(descripcion="Tipo ret item")
        tercero = Tercero.objects.create(
            tipo_identificacion=tipo_id,
            identificacion=f"RET{uuid4().hex[:10]}",
            descripcion="Tercero retrieve",
            activo=True,
        )
        centro = CentroDeCostoFactory(activo=True, descripcion="Centro retrieve")
        item = DocumentoCtItemFactory(
            documento=documento,
            cuenta_contable=cuenta,
            tercero=tercero,
            centro_costo=centro,
            tarifa_origen=Decimal("1.5"),
            valor_tarifa_origen=Decimal("2.5"),
            base_tarifa_origen=Decimal("3.5"),
            tarifa_iva_origen=Decimal("4.5"),
            observaciones="Obs retrieve",
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}{item.id}/")

        data = response.data["data"]
        assert data["cuenta_contable"] == cuenta.id
        assert data["cuenta_contable_cod"] == cuenta.cuenta_contable
        assert data["cuenta_contable_desc"] == cuenta.descripcion
        assert data["tercero"] == tercero.id
        assert data["tercero_identificacion"] == tercero.identificacion
        assert data["tercero_desc"] == tercero.descripcion
        assert data["centro_costo"] == centro.id
        assert data["centro_costo_desc"] == centro.descripcion
        assert Decimal(str(data["tarifa_origen"])) == Decimal("1.5")
        assert data["observaciones"] == "Obs retrieve"
        assert "created_at" in data
        assert "updated_at" in data

    def test_sin_tercero_ni_centro_nulos(self, api_client, admin):
        documento = _documento(admin)
        item = DocumentoCtItemFactory(
            documento=documento,
            cuenta_contable=_cuenta(),
            tercero=None,
            centro_costo=None,
            observaciones="",
            tarifa_origen=Decimal("0"),
            valor_tarifa_origen=Decimal("0"),
            base_tarifa_origen=Decimal("0"),
            tarifa_iva_origen=Decimal("0"),
        )
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}{item.id}/")

        data = response.data["data"]
        assert data["tercero"] is None
        assert data["tercero_identificacion"] is None
        assert data["tercero_desc"] is None
        assert data["centro_costo"] is None
        assert data["centro_costo_desc"] is None
        assert data["observaciones"] == ""
        assert Decimal(str(data["tarifa_origen"])) == Decimal("0")

    def test_consulta_eficiente_select_related(self, admin):
        documento = _documento(admin)
        item = DocumentoCtItemFactory(
            documento=documento,
            cuenta_contable=_cuenta(),
        )

        with CaptureQueriesContext(connection) as ctx:
            resultado = DocumentoCtItemService.obtener(admin, item.id)

        assert resultado.id == item.id
        consultas_item = [
            q for q in ctx.captured_queries if "ctm_documento_item" in q["sql"]
        ]
        assert len(consultas_item) == 1
        assert resultado.cuenta_contable.cuenta_contable
        assert resultado.documento_id == documento.id


@pytest.mark.django_db
class TestDocumentoCtItemRetrieveErrores:
    def test_sin_permiso_docct_001(self, api_client):
        item = DocumentoCtItemFactory()
        user = UserFactory()
        api_client.force_authenticate(user=user)

        response = api_client.get(f"{URL}{item.id}/")

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"

    def test_sin_permiso_servicio(self, admin):
        item = DocumentoCtItemFactory(
            documento=_documento(admin),
            cuenta_contable=_cuenta(),
        )
        user = UserFactory()
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtItemService.obtener(user, item.id)
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"

    def test_item_no_existe(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(f"{URL}999999/")

        assert response.status_code == 404
        assert _error_code(response) == "ITEMDCT_003"

    def test_item_no_existe_servicio(self, admin):
        with pytest.raises(DocumentoCtItemNoEncontradoError) as exc:
            DocumentoCtItemService.obtener(admin, 999999)
        assert exc.value.detail["errors"][0]["code"] == "ITEMDCT_003"
