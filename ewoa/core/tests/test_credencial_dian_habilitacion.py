"""Credenciales MUISCA del paso de resoluciones."""

# pylint: disable=protected-access

import pytest
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.core.models.credencial_dian_habilitacion import CredencialDianHabilitacion
from ewoa.core.serializers.habilitacion_dian import (
    GuardarCredencialDianHabilitacionSerializer,
)
from ewoa.core.tests.test_resolucion_manual import (
    _auth_client,
    _make_user_with_empresa,
)
from ewoa.users.tests.factories import UserFactory
from ewoa.woocommerce.utils.credentials_crypto import _get_fernet

pytestmark = pytest.mark.django_db

URL = "/api/habilitacion-dian/resoluciones/credenciales/"
_TEST_FERNET_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


def _payload(**overrides):
    data = {
        "modo_login": "tercero",
        "tipo_identificacion": "13",
        "nit_representante": "10121823",
        "nit_empresa": "900123456",
        "password": "ClaveMuisca1",
    }
    data.update(overrides)
    return data


@pytest.fixture(autouse=True)
def _fernet_de_prueba():
    _get_fernet.cache_clear()
    with override_settings(FERNET_KEY=_TEST_FERNET_KEY):
        _get_fernet.cache_clear()
        yield
    _get_fernet.cache_clear()


class TestGuardarCredencialDianSerializer:
    def test_tercero_valido(self):
        serializer = GuardarCredencialDianHabilitacionSerializer(data=_payload())
        assert serializer.is_valid(), serializer.errors

    def test_tercero_sin_nit_empresa(self):
        serializer = GuardarCredencialDianHabilitacionSerializer(
            data=_payload(nit_empresa="")
        )
        assert not serializer.is_valid()
        assert "nit_empresa" in serializer.errors

    def test_propio_sin_nit_empresa(self):
        serializer = GuardarCredencialDianHabilitacionSerializer(
            data=_payload(modo_login="propio", nit_empresa="")
        )
        assert serializer.is_valid(), serializer.errors


class TestCredencialDianHabilitacionApi:
    def test_get_sin_registro_devuelve_vacio(self):
        user, _empresa = _make_user_with_empresa()
        response = _auth_client(user).get(URL)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["success"] is True
        assert response.data["data"]["password"] == ""
        assert response.data["data"]["tiene_contrasena"] is False

    def test_put_guarda_cifrada_y_get_rellena(self):
        user, _empresa = _make_user_with_empresa()
        client = _auth_client(user)
        response = client.put(URL, _payload(), format="json")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["nit_empresa"] == "900123456"
        assert response.data["data"]["password"] == "ClaveMuisca1"

        registro = CredencialDianHabilitacion.objects.get()
        assert registro.contrasena_cifrada
        assert "ClaveMuisca1" not in registro.contrasena_cifrada
        assert registro.obtener_contrasena() == "ClaveMuisca1"

        lectura = client.get(URL)
        assert lectura.data["data"]["nit_representante"] == "10121823"
        assert lectura.data["data"]["password"] == "ClaveMuisca1"
        assert lectura.data["data"]["tiene_contrasena"] is True

    def test_rechaza_anonimo(self):
        response = APIClient().put(URL, _payload(), format="json")
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    def test_rechaza_usuario_sin_empresa(self):
        user = UserFactory(empresa=None)
        response = _auth_client(user).put(URL, _payload(), format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["success"] is False
