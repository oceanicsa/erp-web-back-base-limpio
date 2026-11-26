"""
Tests fase 2: CRUD conexiones y envío salida.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.models.conexion import (
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.models.conexion_destino import MetodoHttpConexionDestino
from ewoa.integraciones.models.ejecucion import ResultadoEjecucionIntegracion
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _cliente(empresa_id: int) -> str:
    creado = IntegracionClienteService.crear(
        empresa_id=empresa_id,
        nombre="Test fase2",
        scopes="terceros.crear productos.crear",
    )
    return creado["cliente"].client_id


def test_crear_conexion_pull_y_patch():
    empresa = SuscriptorEmpresaFactory()
    client_id = _cliente(empresa.id)
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    client = APIClient()
    client.force_authenticate(user=user)
    body = {
        "nombre": "CRM pull",
        "modo": "entrada",
        "metodo": "pull",
        "entidad": "terceros",
        "credencial_client_id": client_id,
        "destino": {
            "url_base": "https://api.ejemplo.test",
            "endpoint": "/terceros",
            "metodo_http": "GET",
            "ruta_datos": "data",
        },
        "campos": [
            {
                "campo_oceanic": "identificacion",
                "origen": "nit",
                "obligatorio": True,
                "habilitado": True,
                "tipo_origen": "campo",
            }
        ],
    }
    created = client.post("/api/integraciones/admin/conexiones/", body, format="json")
    assert created.status_code == 201
    cid = created.json()["id"]
    patched = client.patch(
        f"/api/integraciones/admin/conexiones/{cid}/",
        {"nombre": "CRM pull v2", "estado": "activa"},
        format="json",
    )
    assert patched.status_code == 200
    assert patched.json()["nombre"] == "CRM pull v2"


def test_crear_conexion_metodo_invalido():
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        "/api/integraciones/admin/conexiones/",
        {
            "nombre": "X",
            "modo": "entrada",
            "metodo": "push",
            "entidad": "terceros",
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.json()["code"] == "INTEGRACION_CONEXION"


def test_crear_conexion_credencial_inexistente():
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        "/api/integraciones/admin/conexiones/",
        {
            "nombre": "X",
            "modo": "entrada",
            "metodo": "pull",
            "entidad": "terceros",
            "credencial_client_id": "no_existe_xxx",
            "destino": {"url_base": "https://api.ejemplo.test"},
        },
        format="json",
    )
    assert response.status_code == 400


@patch(
    "ewoa.integraciones.services.conexion_envio_service.http_request_json",
    return_value=(200, {}),
)
@patch(
    "ewoa.integraciones.services.conexion_envio_service.cargar_registros_para_envio",
    return_value=[],
)
def test_ejecutar_envio_sin_registros(mock_carga, mock_http):
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    db_alias = alias_bd_empresa(empresa.id)
    from ewoa.integraciones.models.conexion import IntegracionConexion
    from ewoa.integraciones.models.conexion_destino import IntegracionConexionDestino

    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.SALIDA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.API,
        nombre="Vacío",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://destino.test",
        endpoint="/x",
        metodo_http=MetodoHttpConexionDestino.POST,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-envio/"
    )
    assert response.status_code == 201
    body = response.json()
    assert body["total"] == 0
    assert body["resultado"] == ResultadoEjecucionIntegracion.EXITOSA
    mock_http.assert_not_called()


@patch("ewoa.integraciones.services.conexion_envio_service.http_request_json")
@patch(
    "ewoa.integraciones.services.conexion_envio_service.cargar_registros_para_envio",
)
def test_ejecutar_envio_dos_lotes_y_firma(mock_carga, mock_http):
    mock_http.return_value = (200, {})
    mock_carga.return_value = [{"codigo": str(i)} for i in range(150)]
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    db_alias = alias_bd_empresa(empresa.id)
    from ewoa.integraciones.models.conexion import IntegracionConexion
    from ewoa.integraciones.models.conexion_destino import IntegracionConexionDestino
    from ewoa.woocommerce.utils.credentials_crypto import encrypt_credentials

    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.SALIDA,
        entidad="productos",
        metodo=MetodoIntegracionConexion.API,
        nombre="Lotes",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://destino.test",
        endpoint="/push",
        metodo_http=MetodoHttpConexionDestino.POST,
        secreto_firma_cifrado=encrypt_credentials({"secret": "clave-firma-test"}),
    )
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-envio/"
    )
    assert response.status_code == 201
    assert mock_http.call_count == 2
    primera = mock_http.call_args_list[0].kwargs
    assert primera["json_body"]["totalLotes"] == 2
    assert len(primera["json_body"]["data"]) == 100
    headers = primera["headers"]
    assert headers.get("X-OC-Conexion") == str(conexion.id)
    assert headers.get("Idempotency-Key", "").startswith("EJ-")
    assert "X-OC-Firma" in headers


@patch(
    "ewoa.integraciones.services.conexion_envio_service.http_request_json",
    return_value=(200, {"ok": True}),
)
@patch(
    "ewoa.integraciones.services.conexion_envio_service.cargar_registros_para_envio",
    return_value=[{"identificacion": "900", "descripcion": "X"}],
)
def test_ejecutar_envio_salida(mock_carga, mock_http):
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    db_alias = alias_bd_empresa(empresa.id)
    from ewoa.integraciones.models.conexion import IntegracionConexion
    from ewoa.integraciones.models.conexion_destino import IntegracionConexionDestino

    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.SALIDA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.API,
        nombre="Envío tienda",
        estado="activa",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://destino.test",
        endpoint="/oceanic",
        metodo_http=MetodoHttpConexionDestino.POST,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-envio/"
    response = client.post(url)
    assert response.status_code == 201
    assert response.json()["resultado"] == ResultadoEjecucionIntegracion.EXITOSA
    mock_http.assert_called_once()
