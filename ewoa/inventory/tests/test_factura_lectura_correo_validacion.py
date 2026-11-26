"""Tests — validación de lectura IA para facturas recibidas por correo."""

from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from ewoa.inventory.services.correo_factura_compra.factura_desde_correo_service import (
    FacturaDesdeCorreoService,
)
from ewoa.inventory.services.factura_lectura_ia_service import (
    FacturaLecturaError,
    FacturaLecturaIaService,
)


def test_validar_correo_rechaza_suscripcion_google():
    datos = {
        "proveedor_nombre": "Google LLC",
        "proveedor_nit": None,
        "observacion": "Google One suscripción mensual",
    }
    with pytest.raises(FacturaLecturaError, match="recibo digital"):
        FacturaLecturaIaService._validar_factura_compra_correo(datos)


def test_validar_correo_rechaza_sin_nit_colombiano():
    datos = {
        "proveedor_nombre": "Proveedor Internacional",
        "proveedor_nit": "12345",
        "observacion": None,
    }
    with pytest.raises(FacturaLecturaError, match="NIT colombiano"):
        FacturaLecturaIaService._validar_factura_compra_correo(datos)


@patch.object(FacturaLecturaIaService, "_query_terceros")
def test_buscar_tercero_estricto_no_usa_fuzzy(mock_query):
    mock_qs = mock_query.return_value
    mock_qs.filter.return_value.first.return_value = None

    resultado = FacturaLecturaIaService._buscar_tercero_por_nit(
        "901534525", estricto=True
    )

    assert resultado is None
    assert mock_qs.filter.call_count == 2


def test_parse_fecha_usa_fecha_correo_si_ia_devuelve_anio_incoherente():
    hoy = timezone.localdate()
    fecha_correo = datetime(
        hoy.year,
        hoy.month,
        hoy.day,
        tzinfo=ZoneInfo("America/Bogota"),
    )
    parsed = FacturaDesdeCorreoService._parse_fecha(
        "2022-09-17",
        fecha_correo=fecha_correo,
    )
    assert parsed == fecha_correo.date()


def test_parse_fecha_acepta_fecha_ia_plausible():
    hoy = timezone.localdate()
    fecha_ia = (hoy - timedelta(days=10)).isoformat()
    parsed = FacturaDesdeCorreoService._parse_fecha(fecha_ia)
    assert parsed.isoformat() == fecha_ia
