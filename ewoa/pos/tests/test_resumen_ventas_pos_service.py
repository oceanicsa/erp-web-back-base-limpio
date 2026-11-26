"""Pruebas de parsing y contrato ligero de ``ResumenVentasPosService``."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest

from ewoa.pos.services.resumen_ventas_pos_service import ResumenVentasPosService


@pytest.mark.unit
class TestResumenVentasParseRequest:
    def test_bodega_obligatoria(self):
        req = MagicMock()
        req.query_params = {}
        with pytest.raises(ValueError, match="bodega"):
            ResumenVentasPosService._parse_fecha_y_bodega_desde_request(req)

    def test_fecha_opcional_devuelve_none(self):
        req = MagicMock()
        req.query_params = {"bodega": "12"}
        fecha, bodega_id = ResumenVentasPosService._parse_fecha_y_bodega_desde_request(
            req
        )
        assert fecha is None
        assert bodega_id == 12

    def test_bodega_id_alias(self):
        req = MagicMock()
        req.query_params = {"bodega_id": "7", "fecha": "2026-04-01"}
        fecha, bodega_id = ResumenVentasPosService._parse_fecha_y_bodega_desde_request(
            req
        )
        assert fecha == date(2026, 4, 1)
        assert bodega_id == 7

    def test_imprimir_desde_query(self):
        req = MagicMock()
        req.query_params = {"imprimir": "true"}
        assert ResumenVentasPosService._imprimir_desde_request(req) is True
        req.query_params = {"imprimir": "false"}
        assert ResumenVentasPosService._imprimir_desde_request(req) is False
