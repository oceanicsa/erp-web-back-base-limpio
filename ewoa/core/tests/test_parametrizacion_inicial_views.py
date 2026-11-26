"""Tests de integración API — wizard parametrización inicial (pasos 1–5)."""

from decimal import Decimal
from unittest.mock import patch

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.parametrizacion_inicial_service import (
    CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
    CONFIG_PRODUCTO_DEFAULT_TARIFA_INC,
    CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA,
)
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.tests.factories import DianTarifaIncFactory, DianTarifaIvaFactory
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

URLS = {
    "datos_generales": "/api/parametrizacion-inicial/datos-generales/",
    "responsable_iva": "/api/parametrizacion-inicial/responsable-iva/",
    "responsable_inc": "/api/parametrizacion-inicial/responsable-inc/",
    "facturacion_electronica": "/api/parametrizacion-inicial/facturacion-electronica/",
    "manejo_inventario": "/api/parametrizacion-inicial/manejo-inventario/",
    "manejo_propina": "/api/parametrizacion-inicial/manejo-propina/",
    "manejo_bolsa": "/api/parametrizacion-inicial/manejo-bolsa/",
    "manejo_domicilio": "/api/parametrizacion-inicial/manejo-domicilio/",
    "tarifas_producto": "/api/parametrizacion-inicial/tarifas-producto-por-defecto/",
}


def _client(user=None) -> APIClient:
    client = APIClient()
    if user:
        client.force_authenticate(user=user)
    return client


def _user_con_empresa():
    empresa = SuscriptorEmpresaFactory()
    return UserFactory(empresa=empresa), empresa


@patch(
    "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
    return_value="default",
)
class TestParametrizacionAuth:
    def test_endpoints_requieren_autenticacion(self, _mock_db):
        client = _client()
        for url in URLS.values():
            assert client.get(url).status_code == status.HTTP_401_UNAUTHORIZED
            assert client.patch(url, {}).status_code == status.HTTP_401_UNAUTHORIZED


@patch(
    "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
    return_value="default",
)
class TestParametrizacionValidacionPatch:
    @pytest.mark.parametrize(
        "url_key,field,invalid_body,error_code",
        [
            ("responsable_iva", "responsable_iva", {}, "PARAM_001"),
            (
                "responsable_iva",
                "responsable_iva",
                {"responsable_iva": "si"},
                "PARAM_002",
            ),
            (
                "responsable_iva",
                "tarifa_iva_id",
                {"responsable_iva": True, "tarifa_iva_id": "x"},
                "PARAM_003",
            ),
            ("responsable_inc", "responsable_inc", {}, "PARAM_004"),
            ("responsable_inc", "responsable_inc", {"responsable_inc": 1}, "PARAM_005"),
            (
                "responsable_inc",
                "tarifa_inc_id",
                {"responsable_inc": True, "tarifa_inc_id": "bad"},
                "PARAM_006",
            ),
            (
                "facturacion_electronica",
                "maneja_facturacion_electronica",
                {},
                "PARAM_007",
            ),
            (
                "facturacion_electronica",
                "maneja_facturacion_electronica",
                {"maneja_facturacion_electronica": "yes"},
                "PARAM_008",
            ),
            ("manejo_inventario", None, {}, "PARAM_009"),
            (
                "manejo_inventario",
                "maneja_existencias",
                {"maneja_existencias": "no"},
                "PARAM_010",
            ),
            ("manejo_propina", "maneja_propina", {}, "PARAM_011"),
            ("manejo_propina", "maneja_propina", {"maneja_propina": "si"}, "PARAM_012"),
            ("manejo_bolsa", "maneja_bolsa", {}, "PARAM_013"),
            ("manejo_bolsa", "maneja_bolsa", {"maneja_bolsa": "si"}, "PARAM_014"),
            ("manejo_domicilio", "maneja_domicilio", {}, "PARAM_015"),
            (
                "manejo_domicilio",
                "maneja_domicilio",
                {"maneja_domicilio": "si"},
                "PARAM_016",
            ),
        ],
    )
    def test_patch_campos_invalidos_retorna_400(
        self, _mock_db, url_key, field, invalid_body, error_code
    ):
        user, _ = _user_con_empresa()
        client = _client(user)
        response = client.patch(URLS[url_key], invalid_body, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["errors"][0]["code"] == error_code
        assert response.data["errors"][0]["field"] == field


@patch(
    "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
    return_value="default",
)
class TestParametrizacionPatchExitoso:
    def test_manejo_inventario_patch(self, _mock_db):
        user, _ = _user_con_empresa()
        client = _client(user)
        response = client.patch(
            URLS["manejo_inventario"], {"maneja_existencias": True}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["maneja_existencias"] is True

    def test_manejo_propina_patch(self, _mock_db):
        user, _ = _user_con_empresa()
        client = _client(user)
        response = client.patch(
            URLS["manejo_propina"], {"maneja_propina": True}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["maneja_propina"] is True

    def test_manejo_bolsa_patch(self, _mock_db):
        user, _ = _user_con_empresa()
        client = _client(user)
        response = client.patch(
            URLS["manejo_bolsa"], {"maneja_bolsa": True}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["maneja_bolsa"] is True

    def test_manejo_domicilio_patch(self, _mock_db):
        user, _ = _user_con_empresa()
        client = _client(user)
        response = client.patch(
            URLS["manejo_domicilio"], {"maneja_domicilio": False}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["maneja_domicilio"] is False

    def test_responsable_inc_patch(self, _mock_db):
        user, _ = _user_con_empresa()
        tarifa = DianTarifaIncFactory(porcentaje=Decimal("8"))
        client = _client(user)
        response = client.patch(
            URLS["responsable_inc"],
            {"responsable_inc": True, "tarifa_inc_id": tarifa.id},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["tarifa_inc_default_id"] == tarifa.id

    def test_tarifas_producto_get_incluye_defaults(self, _mock_db):
        user, _ = _user_con_empresa()
        iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        inc = DianTarifaIncFactory(porcentaje=Decimal("4"))
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA,
            defaults={"valor_numero": iva.id},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_PRODUCTO_DEFAULT_TARIFA_INC,
            defaults={"valor_numero": inc.id},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
            defaults={"valor_booleano": True},
        )
        client = _client(user)
        response = client.get(URLS["tarifas_producto"])
        assert response.status_code == status.HTTP_200_OK
        data = response.data["data"]
        assert data["tarifa_iva_default_id"] == iva.id
        assert data["tarifa_inc_default_id"] == inc.id
        assert data["maneja_existencias_default"] is True


@patch("ewoa.core.services.parametrizacion_inicial_service.get_empresa_comercial")
class TestParametrizacionDatosGeneralesView:
    def test_get_datos_generales(self, mock_get):
        user, _ = _user_con_empresa()
        mock_get.return_value = {
            "empresa": {
                "razon_social": "Acme SAS",
                "nit": "900123456",
                "email": "acme@test.com",
            }
        }
        client = _client(user)
        response = client.get(URLS["datos_generales"])
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["razon_social"] == "Acme SAS"

    @patch("ewoa.core.services.parametrizacion_inicial_service.patch_empresa_comercial")
    def test_patch_datos_generales(self, mock_patch, mock_get):
        user, _ = _user_con_empresa()
        mock_get.return_value = {
            "empresa": {
                "razon_social": "Acme SAS",
                "nit": "900123456",
                "email": "nuevo@test.com",
            }
        }
        client = _client(user)
        response = client.patch(
            URLS["datos_generales"], {"email": "nuevo@test.com"}, format="json"
        )
        assert response.status_code == status.HTTP_200_OK
        mock_patch.assert_called_once()
        assert response.data["data"]["email"] == "nuevo@test.com"
