from unittest.mock import MagicMock, patch

import pytest

from ewoa.common.tests.factories import CiudadFactory, TerceroFactory
from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.informes_personalizables.services import (
    informe_pdf_service,
    informe_query_service,
)
from ewoa.informes_personalizables.tests.factories import estructura_payload
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    GrupoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db

URL = "/api/informes-personalizables/estructuras/"
PREVIEW_URL = "/api/informes-personalizables/preview-pdf/"


def _auth(api_client, user):
    api_client.force_authenticate(user)
    return api_client


def test_preview_pdf_stateless(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    payload = {
        **estructura_payload(),
        "layout_pdf": {
            "bloques": ["encabezado", "tabla_datos"],
            "estilos": {"accent": "#3854c1"},
            "opciones": {"filasAlternadas": True, "densidadCompacta": False},
        },
    }
    response = api_client.post(PREVIEW_URL, payload, format="json")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    pdf_bytes = b"".join(response.streaming_content)
    assert pdf_bytes.startswith(b"%PDF")


def test_preview_pdf_rechaza_color_invalido(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    payload = estructura_payload(
        layout_pdf={
            "bloques": ["tabla_datos"],
            "estilos": {"accent": "rojo"},
        }
    )
    response = api_client.post(PREVIEW_URL, payload, format="json")
    assert response.status_code == 400


def test_pdf_preview_estructura_guardada(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(URL, estructura_payload(), format="json")
    estructura_id = created.data["data"]["id"]
    response = api_client.post(f"{URL}{estructura_id}/pdf/preview/", {}, format="json")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"


def test_pdf_preview_estructura_rechaza_fuente_inyectada(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(URL, estructura_payload(), format="json")
    estructura_id = created.data["data"]["id"]
    response = api_client.post(
        f"{URL}{estructura_id}/pdf/preview/",
        {
            "layout_pdf": {
                "bloques": ["tabla_datos"],
                "estilos": {"fontFamily": "Arial; } @import url(http://interno/x);"},
            }
        },
        format="json",
    )
    assert response.status_code == 400


@patch("ewoa.informes_personalizables.services.informe_pdf_service.HTML")
def test_generar_pdf_usa_weasyprint(mock_html_cls, api_client):
    instancia = MagicMock()
    instancia.write_pdf.return_value = b"%PDF-1.4 mock"
    mock_html_cls.return_value = instancia

    user = AdminFactory()
    _auth(api_client, user)
    created = api_client.post(URL, estructura_payload(), format="json")
    estructura_id = created.data["data"]["id"]
    response = api_client.post(f"{URL}{estructura_id}/pdf/", {}, format="json")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    mock_html_cls.assert_called_once()
    instancia.write_pdf.assert_called_once()


def test_content_disposition_sanitiza_nombre_malicioso(api_client):
    user = AdminFactory()
    _auth(api_client, user)
    payload = estructura_payload(nombre='Informe"; evil=1')
    created = api_client.post(URL, payload, format="json")
    estructura_id = created.data["data"]["id"]
    response = api_client.get(f"{URL}{estructura_id}/excel/")
    assert response.status_code == 200
    disposition = response["Content-Disposition"]
    assert "evil=1" not in disposition
    assert disposition.startswith('attachment; filename="Informe_evil1.xlsx"')


def test_ejecutar_facturas_venta_con_anotaciones(api_client):
    user = AdminFactory()
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )
    DocumentoFactory(
        tipo_de_documento=tipo,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
        tercero=TerceroFactory(descripcion="Cliente informe test"),
    )
    _auth(api_client, user)
    payload = estructura_payload(
        nombre="Facturas venta test",
        tabla_base="facturas_venta",
        campos=[
            {"key": "prefijo", "orden": 0},
            {"key": "numero", "orden": 1},
            {"key": "fecha", "orden": 2},
            {"key": "tercero", "orden": 3},
            {"key": "valor", "orden": 4},
            {"key": "estado", "orden": 5},
        ],
        filtros_default={
            "fecha_desde": "2000-01-01",
            "fecha_hasta": "2099-12-31",
        },
    )
    created = api_client.post(URL, payload, format="json")
    assert created.status_code == 201
    estructura_id = created.data["data"]["id"]
    resultado = api_client.post(f"{URL}{estructura_id}/ejecutar/", {}, format="json")
    assert resultado.status_code == 200
    data = resultado.data["data"]
    assert data["count"] >= 1
    keys = [col["key"] for col in data["columnas"]]
    assert "prefijo" in keys
    assert "estado" in keys


def test_columnas_pdf_tienen_ancho_porcentual():
    columnas = informe_pdf_service._columnas_con_alineacion(
        [
            {"key": "nombre", "label": "Nombre", "tipo": "texto"},
            {"key": "tipo_id", "label": "Tipo", "tipo": "lista"},
            {"key": "activo", "label": "Activo", "tipo": "booleano"},
        ]
    )
    assert len(columnas) == 3
    assert all("width_pct" in col for col in columnas)
    assert abs(sum(col["width_pct"] for col in columnas) - 100.0) < 0.02


def test_pdf_service_filtros_legibles():
    estructura = EstructuraInforme(
        nombre="Demo",
        tabla_base="facturas_venta",
        campos=[{"key": "prefijo", "orden": 0}],
        filtros_habilitados=["fecha_desde"],
        filtros_default={"fecha_desde": "2026-01-01", "fecha_hasta": "2026-01-31"},
    )
    resultado = informe_pdf_service._resultado_muestra(estructura)
    items = resultado["filtros_items"]
    assert len(items) == 1
    assert items[0]["label"] == "Rango de fechas"
    assert items[0]["valor"] == "2026-01-01 — 2026-01-31"


def test_pdf_preview_filtros_sin_fechas_fantasma():
    estructura = EstructuraInforme(
        nombre="Terceros demo",
        tabla_base="terceros",
        campos=[{"key": "nombre", "orden": 0}, {"key": "ciudad", "orden": 1}],
        filtros_habilitados=["vendedor_ids", "ciudad_id"],
        filtros_default={},
    )
    resultado = informe_pdf_service._resultado_muestra(estructura)
    items = resultado["filtros_items"]
    labels = [item["label"] for item in items]
    assert labels == ["Vendedor", "Ciudad"]
    assert all(item["valor"] == "—" for item in items)
    assert "fecha_desde" not in resultado["filtros_aplicados"]
    assert "fecha_hasta" not in resultado["filtros_aplicados"]


def test_filtros_items_resuelve_ciudad_por_nombre():
    ciudad = CiudadFactory(descripcion="Medellín")
    items = informe_pdf_service._filtros_items(
        "terceros",
        {"ciudad_id": ciudad.id},
    )
    assert len(items) == 1
    assert items[0]["label"] == "Ciudad"
    assert items[0]["valor"] == "Medellín"


def test_filtros_items_resuelve_grupos_por_nombre():
    grupo = GrupoFactory(descripcion="Electrónicos")
    items = informe_pdf_service._filtros_items(
        "productos",
        {"grupo_ids": [grupo.id]},
    )
    assert len(items) == 1
    assert items[0]["label"] == "Grupos"
    assert items[0]["valor"] == "Electrónicos"


def test_filtros_items_omite_fecha_hasta_si_hay_rango():
    items = informe_pdf_service._filtros_items(
        "facturas_venta",
        {"fecha_desde": "2026-01-01", "fecha_hasta": "2026-01-31"},
    )
    assert len(items) == 1
    assert items[0]["label"] == "Rango de fechas"
    assert items[0]["valor"] == "2026-01-01 — 2026-01-31"


def test_layout_acepta_textos_libres_camelcase():
    layout = {
        "bloques": ["encabezado", "texto_libre:abc123", "tabla_datos"],
        "textosLibres": [
            {"id": "abc123", "contenido": "Nota visible", "alineacion": "left"}
        ],
        "ordenColumnas": ["nombre"],
    }
    from ewoa.informes_personalizables.serializers.estructura_informe import (
        _validar_layout,
    )

    validado = _validar_layout(layout, frozenset({"nombre"}))
    assert validado["textos_libres"][0]["contenido"] == "Nota visible"
    assert "texto_libre:abc123" in validado["bloques"]


def test_query_service_values_no_falla_con_alias_distinto():
    user = AdminFactory()
    estructura = EstructuraInforme.objects.create(
        usuario=user,
        nombre="FV",
        tabla_base="facturas_venta",
        campos=[
            {"key": "tercero", "orden": 0},
            {"key": "valor", "orden": 1},
        ],
        filtros_default={"fecha_desde": "2000-01-01", "fecha_hasta": "2099-12-31"},
    )
    resultado = informe_query_service.ejecutar(estructura, para_export=True)
    assert "columnas" in resultado
    assert resultado["filas"] is not None
