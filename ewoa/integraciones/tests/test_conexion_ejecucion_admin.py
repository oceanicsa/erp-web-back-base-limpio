"""
API admin: ejecutar pull y listar ejecuciones.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.models.conexion import (
    EstadoIntegracionConexion,
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.models.conexion_destino import (
    IntegracionConexionDestino,
    MetodoHttpConexionDestino,
)
from ewoa.integraciones.models.ejecucion import (
    IntegracionEjecucion,
    ResultadoEjecucionIntegracion,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _conexion_pull(empresa_id: int) -> IntegracionConexion:
    db_alias = alias_bd_empresa(empresa_id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="Pull prueba",
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://api.ejemplo.test",
        endpoint="/items",
        metodo_http=MetodoHttpConexionDestino.GET,
        ruta_datos="data",
    )
    return conexion


@patch(
    "ewoa.integraciones.services.conexion_pull_service.http_request_json",
    return_value=(200, {"data": []}),
)
def test_admin_ejecutar_pull(mock_http):
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    conexion = _conexion_pull(empresa.id)
    client = APIClient()
    client.force_authenticate(user=user)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-pull/"
    response = client.post(url)
    assert response.status_code == 201
    body = response.json()
    assert body["resultado"] == ResultadoEjecucionIntegracion.EXITOSA
    assert body["total"] == 0
    assert body["respuesta_partner"]["http_status"] == 200
    assert body["respuesta_partner"]["cuerpo"] == {"data": []}
    mock_http.assert_called_once()


@patch(
    "ewoa.integraciones.services.conexion_pull_service.http_request_json",
    return_value=(200, {"data": []}),
)
def test_admin_ejecutar_pull_en_borrador(mock_http):
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="Pull borrador",
        estado=EstadoIntegracionConexion.BORRADOR,
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://api.ejemplo.test",
        endpoint="/items",
        metodo_http=MetodoHttpConexionDestino.GET,
        ruta_datos="data",
    )
    client = APIClient()
    client.force_authenticate(user=user)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-pull/"
    response = client.post(url)
    assert response.status_code == 201
    mock_http.assert_called_once()


@patch(
    "ewoa.integraciones.services.conexion_pull_service.http_request_json",
    return_value=(502, {"error": "bad gateway"}),
)
def test_admin_ejecutar_pull_guarda_respuesta_http_error(mock_http):
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    conexion = _conexion_pull(empresa.id)
    client = APIClient()
    client.force_authenticate(user=user)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-pull/"
    response = client.post(url)
    assert response.status_code == 400
    db_alias = alias_bd_empresa(empresa.id)
    ej = IntegracionEjecucion.objects.using(db_alias).latest("id")
    assert ej.respuesta_partner["http_status"] == 502
    assert ej.respuesta_partner["cuerpo"] == {"error": "bad gateway"}
    mock_http.assert_called_once()


def test_admin_lista_ejecuciones():
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    conexion = _conexion_pull(empresa.id)
    db_alias = alias_bd_empresa(empresa.id)
    IntegracionEjecucion.objects.using(db_alias).create(
        conexion=conexion,
        resultado=ResultadoEjecucionIntegracion.EXITOSA,
        total=1,
        exitosos=1,
    )
    client = APIClient()
    client.force_authenticate(user=user)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecuciones/"
    response = client.get(url)
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["data"][0]["codigo"].startswith("EJ-")


def test_admin_lista_y_detalle_conexion():
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    conexion = _conexion_pull(empresa.id)
    client = APIClient()
    client.force_authenticate(user=user)
    list_resp = client.get("/api/integraciones/admin/conexiones/")
    assert list_resp.status_code == 200
    ids = [row["id"] for row in list_resp.json()["data"]]
    assert str(conexion.id) in ids
    detail = client.get(f"/api/integraciones/admin/conexiones/{conexion.id}/")
    assert detail.status_code == 200
    body = detail.json()
    assert body["metodo"] == "pull"
    assert body["destino"]["url_base"] == "https://api.ejemplo.test"
