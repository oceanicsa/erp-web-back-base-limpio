from unittest.mock import MagicMock, patch

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.informes_personalizables.errors import (
    InformePersonalizableDatosInvalidosError,
)
from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.informes_personalizables.services import informe_query_service
from ewoa.informes_personalizables.tests.factories import (
    crear_estructura,
    estructura_payload,
)
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db

URL = "/api/informes-personalizables/estructuras/"


def _auth(api_client, user):
    api_client.force_authenticate(user)
    return api_client


def test_export_respeta_tope_filas(monkeypatch):
    estructura, _usuario = crear_estructura(
        tabla_base="terceros",
        campos=[{"key": "identificacion", "orden": 0}],
    )
    monkeypatch.setattr(informe_query_service, "EXPORT_ROW_CAP", 2)

    class QsStub:
        def filter(self, *args, **kwargs):
            return self

        def annotate(self, *args, **kwargs):
            return self

        def distinct(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

        def aggregate(self, **kwargs):
            return {}

        def values(self, *args, **kwargs):
            return self

        def count(self):
            return 5

        def __getitem__(self, key):
            if isinstance(key, slice):
                stop = key.stop or 0
                return [{"identificacion": f"ID-{index}"} for index in range(stop)]
            raise TypeError(key)

    monkeypatch.setattr(
        informe_query_service, "_queryset", lambda tabla_base, filtros: QsStub()
    )
    resultado = informe_query_service.ejecutar(estructura, para_export=True)
    assert len(resultado["filas"]) == 2
    assert resultado["count"] == 5


def test_ejecutar_terceros_devuelve_campos_seleccionados(api_client):
    user = AdminFactory()
    tercero = TerceroFactory()
    _auth(api_client, user)
    created = api_client.post(URL, estructura_payload(), format="json")
    estructura_id = created.data["data"]["id"]
    response = api_client.post(f"{URL}{estructura_id}/ejecutar/", {}, format="json")
    assert response.status_code == 200
    data = response.data["data"]
    keys = [c["key"] for c in data["columnas"]]
    assert keys == ["identificacion", "nombre"]
    assert data["count"] >= 1
    identificaciones = [fila["identificacion"] for fila in data["filas"]]
    assert tercero.identificacion in identificaciones


def test_override_filtros_no_persiste(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(
        URL,
        estructura_payload(filtros_default={"es_cliente": True}),
        format="json",
    )
    estructura_id = created.data["data"]["id"]
    api_client.post(
        f"{URL}{estructura_id}/ejecutar/",
        {"es_cliente": False},
        format="json",
    )
    estructura = EstructuraInforme.objects.get(pk=estructura_id)
    assert estructura.filtros_default == {"es_cliente": True}


def test_query_service_rechaza_campo_fuera_de_allowlist():
    user = AdminFactory()
    estructura = EstructuraInforme.objects.create(
        usuario=user,
        nombre="Hack",
        tabla_base="terceros",
        campos=[{"key": "password", "orden": 0}],
    )
    with pytest.raises(InformePersonalizableDatosInvalidosError):
        informe_query_service.ejecutar(estructura)


def test_filtros_default_rechaza_claves_fuera_de_allowlist(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    response = api_client.post(
        URL,
        estructura_payload(
            filtros_default={"identificacion": "123", "es_cliente": True}
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["filtros_default"] == {"es_cliente": True}


def test_rechaza_orden_invalido(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    payload = estructura_payload(
        campos=[{"key": "identificacion", "orden": "x"}, {"key": "nombre", "orden": 1}]
    )
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400


def _payload_facturas(**overrides):
    data = estructura_payload(
        nombre="Facturas venta fechas",
        tabla_base="facturas_venta",
        campos=[
            {"key": "prefijo", "orden": 0},
            {"key": "numero", "orden": 1},
        ],
        filtros_default={},
    )
    data.update(overrides)
    return data


def test_ejecutar_facturas_exige_rango_fechas(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(URL, _payload_facturas(), format="json")
    assert created.status_code == 201
    resultado = api_client.post(
        f"{URL}{created.data['data']['id']}/ejecutar/", {}, format="json"
    )
    assert resultado.status_code == 400


@patch("ewoa.informes_personalizables.services.informe_pdf_service.HTML")
def test_pdf_get_aplica_fecha_desde_query_param(mock_html_cls, api_client):
    instancia = MagicMock()
    instancia.write_pdf.return_value = b"%PDF-1.4 mock"
    mock_html_cls.return_value = instancia

    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(URL, _payload_facturas(), format="json")
    estructura_id = created.data["data"]["id"]

    sin_fecha = api_client.get(f"{URL}{estructura_id}/pdf/")
    assert sin_fecha.status_code == 400

    con_fecha = api_client.get(
        f"{URL}{estructura_id}/pdf/",
        {"fecha_desde": "2026-01-01", "fecha_hasta": "2026-12-31"},
    )
    assert con_fecha.status_code == 200
    assert con_fecha["Content-Type"] == "application/pdf"


def test_pdf_y_excel_sin_filas(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(
        URL,
        estructura_payload(filtros_default={"es_proveedor": True}),
        format="json",
    )
    estructura_id = created.data["data"]["id"]
    pdf = api_client.get(f"{URL}{estructura_id}/pdf/")
    excel = api_client.get(f"{URL}{estructura_id}/excel/")
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    assert excel.status_code == 200
    assert "spreadsheet" in excel["Content-Type"]


def test_totales_usan_conteo_total_no_solo_pagina(api_client):
    user = AdminFactory()
    for _ in range(3):
        TerceroFactory(es_cliente=True, es_proveedor=False)
    _auth(api_client, user)
    created = api_client.post(
        URL,
        estructura_payload(
            campos=[
                {"key": "identificacion", "orden": 0},
                {"key": "nombre", "orden": 1},
            ],
            filtros_default={"es_cliente": True},
        ),
        format="json",
    )
    estructura_id = created.data["data"]["id"]
    response = api_client.post(
        f"{URL}{estructura_id}/ejecutar/?page=1&page_size=1",
        {},
        format="json",
    )
    data = response.data["data"]
    assert data["count"] >= 3
    assert len(data["filas"]) == 1
