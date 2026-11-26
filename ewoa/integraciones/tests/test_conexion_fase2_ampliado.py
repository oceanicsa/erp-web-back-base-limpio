"""
Lote ampliado fase 2: programación, catálogo, respuestas partner, destino.
"""

from __future__ import annotations

from datetime import datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from rest_framework.test import APIClient

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.models.conexion import (
    EstadoIntegracionConexion,
    FrecuenciaProgramacionConexion,
    IntegracionConexion,
    MetodoIntegracionConexion,
    ModoIntegracionConexion,
)
from ewoa.integraciones.models.conexion_campo import IntegracionConexionCampo
from ewoa.integraciones.models.conexion_destino import (
    IntegracionConexionDestino,
    MetodoHttpConexionDestino,
    TipoAuthConexionDestino,
)
from ewoa.integraciones.models.ejecucion import (
    IntegracionEjecucionItem,
    ModoEjecucionIntegracion,
    ResultadoEjecucionIntegracion,
)
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.conexion_programacion_catalog_sync import (
    reindex_programacion_conexiones_catalogo,
)
from ewoa.integraciones.services.conexion_programacion_service import (
    debe_ejecutar_programada,
    marcar_programacion_ejecutada,
)
from ewoa.integraciones.services.conexion_programada_runner_service import (
    ejecutar_conexiones_programadas_pendientes,
)
from ewoa.integraciones.services.conexion_respuesta_util import (
    empaquetar_respuesta_http,
    recortar_datos_origen,
)
from ewoa.integraciones.services.integracion_http_externo_util import (
    cabeceras_destino_completas,
    normalizar_headers_extra,
)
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


def test_empaquetar_respuesta_json_y_texto():
    ok = empaquetar_respuesta_http(200, {"ok": True}, max_bytes=500)
    assert ok["cuerpo"] == {"ok": True}
    txt = empaquetar_respuesta_http(500, "error plano", max_bytes=500)
    assert txt["cuerpo_texto"] == "error plano"


def test_empaquetar_respuesta_truncada():
    grande = {"x": "y" * 20000}
    out = empaquetar_respuesta_http(200, grande, max_bytes=100)
    assert out.get("truncado") is True


def test_recortar_datos_origen_dict():
    raw = {"nit": "900", "nombre": "Acme"}
    assert recortar_datos_origen(raw) == raw


def test_normalizar_headers_extra_mapa():
    assert normalizar_headers_extra({"A": "1"}) == {"A": "1"}


def test_cabeceras_destino_incluye_headers_extra():
    destino = IntegracionConexionDestino(
        tipo_auth=TipoAuthConexionDestino.NONE,
        headers_extra=[{"nombre": "X-Tenant", "valor": "99"}],
    )
    headers = cabeceras_destino_completas(destino, {})
    assert headers["X-Tenant"] == "99"


def test_reindex_catalogo_true_si_hay_programacion():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
        programacion_habilitada=True,
        programacion_hora=time(8, 0),
    )
    reindex_programacion_conexiones_catalogo(empresa.id)
    flag = (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa.id)
        .values_list("integraciones_conexiones_programadas_activo", flat=True)
        .first()
    )
    assert flag is True


def test_reindex_catalogo_false_sin_programacion():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
        programacion_habilitada=False,
    )
    reindex_programacion_conexiones_catalogo(empresa.id)
    flag = (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa.id)
        .values_list("integraciones_conexiones_programadas_activo", flat=True)
        .first()
    )
    assert flag is False


def test_patch_programacion_actualiza_catalogo():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
        estado=EstadoIntegracionConexion.ACTIVA,
    )
    client = _staff_client(empresa.id)
    response = client.patch(
        f"/api/integraciones/admin/conexiones/{conexion.id}/",
        {
            "programacion_habilitada": True,
            "programacion_hora": "09:00:00",
            "programacion_cada_dias": 3,
            "programacion_frecuencia": FrecuenciaProgramacionConexion.INTERVALO,
        },
        format="json",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["programacion_hora"] == "09:00:00"
    assert body["programacion_cada_dias"] == 3
    flag = (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa.id)
        .values_list("integraciones_conexiones_programadas_activo", flat=True)
        .first()
    )
    assert flag is True


def test_patch_programacion_hora_con_minutos_rechazada():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
    )
    client = _staff_client(empresa.id)
    response = client.patch(
        f"/api/integraciones/admin/conexiones/{conexion.id}/",
        {
            "programacion_habilitada": True,
            "programacion_hora": "09:30:00",
            "programacion_cada_dias": 1,
        },
        format="json",
    )
    assert response.status_code == 400


def test_debe_ejecutar_no_si_estado_borrador():
    conexion = IntegracionConexion(
        programacion_habilitada=True,
        programacion_hora=time(8, 0),
        programacion_cada_dias=1,
        estado=EstadoIntegracionConexion.BORRADOR,
        activo=True,
    )
    tz = ZoneInfo("America/Bogota")
    assert not debe_ejecutar_programada(
        conexion,
        ahora=datetime(2026, 10, 30, 8, 0, tzinfo=tz),
    )


@patch(_PULL_HTTP, return_value=(200, {"data": []}))
def test_runner_programado_ejecuta_pull(mock_http):
    empresa = SuscriptorEmpresaFactory()
    SuscriptorEmpresa.objects.using("default").filter(pk=empresa.id).update(
        integraciones_conexiones_programadas_activo=True,
    )
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
        estado=EstadoIntegracionConexion.ACTIVA,
        programacion_habilitada=True,
        programacion_hora=time(8, 0),
        programacion_cada_dias=1,
    )
    IntegracionConexionDestino.objects.using(db_alias).create(
        conexion=conexion,
        url_base="https://api.ejemplo.test",
        endpoint="/t",
        metodo_http=MetodoHttpConexionDestino.GET,
        ruta_datos="data",
    )
    tz = ZoneInfo("America/Bogota")
    fixed = datetime(2026, 10, 30, 8, 0, tzinfo=tz)
    patch_zona = (
        "ewoa.integraciones.services.conexion_programacion_service."
        "_ahora_en_zona_conexion"
    )
    with patch(patch_zona, return_value=fixed):
        stats = ejecutar_conexiones_programadas_pendientes(empresa_id=empresa.id)
    assert stats["ejecutadas"] == 1
    mock_http.assert_called_once()
    conexion = (
        IntegracionConexion.objects.using(db_alias).filter(pk=conexion.pk).first()
    )
    assert conexion.programacion_ultima_ejecucion is not None


@patch(
    _PULL_APLICAR,
    side_effect=IntegracionNegocioError("dato invalido", code="INTEGRACION_ENTRADA"),
)
@patch(_PULL_HTTP, return_value=(200, {"data": [{"nit": "1"}]}))
def test_pull_item_guarda_datos_origen_si_rechaza(mock_http, mock_aplicar):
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
    assert response.json()["fallidos"] == 1
    item = IntegracionEjecucionItem.objects.using(db_alias).first()
    assert item.datos_origen.get("nit") == "1"


@patch(_ENVIO_HTTP, return_value=(201, {"job": "ok-1"}))
@patch(
    "ewoa.integraciones.services.conexion_envio_service.cargar_registros_para_envio",
    return_value=[{"codigo": "A1"}],
)
def test_envio_item_guarda_respuesta_partner(mock_carga, mock_http):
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
    item = IntegracionEjecucionItem.objects.using(db_alias).first()
    assert item.respuesta_partner["http_status"] == 201
    assert item.respuesta_partner["cuerpo"] == {"job": "ok-1"}
    assert item.datos_origen.get("entidad") == "productos"
    assert item.datos_origen.get("data") == [{"codigo": "A1"}]


@patch(_PULL_HTTP, return_value=(200, {"data": []}))
def test_pull_http_incluye_header_extra(mock_http):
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
        headers_extra=[{"nombre": "X-Test", "valor": "si"}],
    )
    client = _staff_client(empresa.id)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecutar-pull/"
    client.post(url)
    headers = mock_http.call_args.kwargs.get("headers") or {}
    assert headers.get("X-Test") == "si"


def test_marcar_programacion_ejecutada_persiste():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
    )
    marcar_programacion_ejecutada(conexion, db_alias=db_alias)
    conexion = (
        IntegracionConexion.objects.using(db_alias).filter(pk=conexion.pk).first()
    )
    assert conexion.programacion_ultima_ejecucion is not None


def test_listar_ejecuciones_incluye_respuesta_partner_en_json():
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    conexion = IntegracionConexion.objects.using(db_alias).create(
        modo=ModoIntegracionConexion.ENTRADA,
        entidad="terceros",
        metodo=MetodoIntegracionConexion.PULL,
        nombre="P",
    )
    from ewoa.integraciones.models.ejecucion import IntegracionEjecucion

    ej = IntegracionEjecucion.objects.using(db_alias).create(
        conexion=conexion,
        modo_ejecucion=ModoEjecucionIntegracion.PROGRAMADO,
        resultado=ResultadoEjecucionIntegracion.EXITOSA,
        respuesta_partner={"http_status": 200, "cuerpo": []},
    )
    client = _staff_client(empresa.id)
    url = f"/api/integraciones/admin/conexiones/{conexion.id}/ejecuciones/"
    data = client.get(url).json()
    assert data["data"][0]["respuesta_partner"]["http_status"] == 200
    assert data["data"][0]["modo_ejecucion"] == "programado"
    _ = ej  # id usado en queryset
