"""
Cobertura restante fase 2: reglas admin y fallos HTTP.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.models.conexion import (
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.models.conexion_campo import IntegracionConexionCampo
from ewoa.integraciones.models.conexion_destino import (
    IntegracionConexionDestino,
    MetodoHttpConexionDestino,
)
from ewoa.integraciones.models.ejecucion import ResultadoEjecucionIntegracion
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

_PULL_HTTP = "ewoa.integraciones.services.conexion_pull_service.http_request_json"
_ENVIO_HTTP = "ewoa.integraciones.services.conexion_envio_service.http_request_json"
_PULL_APLICAR = (
    "ewoa.integraciones.services.conexion_pull_service."
    "IntegracionConexionPullAplicarService.aplicar"
)


def _staff_client(empresa_id: int) -> APIClient:
    user = UserFactory(empresa_id=empresa_id, is_staff=True)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def test_crear_conexion_salida_envio():
    empresa = SuscriptorEmpresaFactory()
    client = _staff_client(empresa.id)
    response = client.post(
        "/api/integraciones/admin/conexiones/",
        {
            "nombre": "Push tienda",
            "modo": "salida",
            "metodo": "api",
            "entidad": "productos",
            "destino": {
                "url_base": "https://partner.test",
                "endpoint": "/in",
                "metodo_http": "POST",
            },
        },
        format="json",
    )
    assert response.status_code == 201
    body = response.json()
    assert body["modo"] == "salida"
    assert body["metodo"] == "api"


def test_patch_reemplaza_lista_campos():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="productos",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
    )
    IntegracionConexionCampo.objects.using(db_alias).create(
        conexion=conexion,
        campo_oceanic="codigo",
        origen="sku",
        habilitado=True,
    )
    client = _staff_client(empresa.id)
    response = client.patch(
        f"/api/integraciones/admin/conexiones/{conexion.id}/",
        {
            "campos": [
                {
                    "campo_oceanic": "descripcion",
                    "origen": "name",
                    "habilitado": True,
                    "tipo_origen": "campo",
                }
            ]
        },
        format="json",
    )
    assert response.status_code == 200
    campos = response.json()["campos"]
    assert len(campos) == 1
    assert campos[0]["campo_oceanic"] == "descripcion"


def test_ejecutar_pull_rechaza_conexion_salida():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.SALIDA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.API,
        nombre="S",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://x.test",
        endpoint="/",
        metodo_http=MetodoHttpConexionDestino.POST,
    )
    client = _staff_client(empresa.id)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-pull/"
    assert client.post(url).status_code == 400


def test_ejecutar_envio_rechaza_conexion_entrada_pull():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://x.test",
        endpoint="/",
        metodo_http=MetodoHttpConexionDestino.GET,
    )
    client = _staff_client(empresa.id)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-envio/"
    assert client.post(url).status_code == 400


@patch(_PULL_HTTP, return_value=(502, {"error": "down"}))
def test_pull_destino_http_error(mock_http):
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://api.ejemplo.test",
        endpoint="/t",
        metodo_http=MetodoHttpConexionDestino.GET,
        ruta_datos="data",
    )
    client = _staff_client(empresa.id)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-pull/"
    response = client.post(url)
    assert response.status_code == 400
    mock_http.assert_called_once()


@patch(_PULL_APLICAR, return_value=42)
@patch(_PULL_HTTP, return_value=(200, {"data": [{"nit": "900"}]}))
def test_pull_aplica_registros_desde_http(mock_http, mock_aplicar):
    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="C",
        scopes="terceros.crear",
    )
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
        credencial_client_id=creado["cliente"].client_id,
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://api.ejemplo.test",
        endpoint="/t",
        metodo_http=MetodoHttpConexionDestino.GET,
        ruta_datos="data",
    )
    IntegracionConexionCampo.objects.using(db_alias).create(
        conexion=conexion,
        campo_oceanic="identificacion",
        origen="nit",
        habilitado=True,
    )
    client = _staff_client(empresa.id)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-pull/"
    response = client.post(url)
    assert response.status_code == 201
    body = response.json()
    assert body["exitosos"] == 1
    assert body["resultado"] == ResultadoEjecucionIntegracion.EXITOSA
    mock_aplicar.assert_called_once()


@patch(_ENVIO_HTTP, return_value=(422, {"detail": "bad"}))
@patch(
    "ewoa.integraciones.services.conexion_envio_service.cargar_registros_para_envio",
    return_value=[{"codigo": "A1"}],
)
def test_envio_destino_422_marca_fallido(mock_carga, mock_http):
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.SALIDA,
        entidad="productos",
        metodo=MetodoIntegracionConexion.API,
        nombre="E",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://destino.test",
        endpoint="/x",
        metodo_http=MetodoHttpConexionDestino.POST,
    )
    client = _staff_client(empresa.id)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-envio/"
    response = client.post(url)
    assert response.status_code == 201
    assert response.json()["resultado"] == ResultadoEjecucionIntegracion.FALLIDA
