"""Tests del servicio de documentos pendientes desde el Portal."""

from __future__ import annotations

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.conciliacion.services.documentos_portal_service import (
    ConciliacionDocumentoPortalError,
    _buscar_tercero_por_nit,
    _parse_decimal,
)

pytestmark = pytest.mark.django_db


class TestParseDecimal:
    def test_valores_validos(self):
        from decimal import Decimal

        assert _parse_decimal("1500.50", "total") == Decimal("1500.50")
        assert _parse_decimal("1500,50", "total") == Decimal("1500.50")
        assert _parse_decimal(1500.5, "total") == Decimal("1500.5")
        assert _parse_decimal(2000, "total") == Decimal("2000")
        assert _parse_decimal(None, "total") == Decimal("0")
        assert _parse_decimal("", "total") == Decimal("0")

    def test_valor_invalido_lanza_error(self):
        with pytest.raises(ConciliacionDocumentoPortalError) as exc:
            _parse_decimal("no-es-numero", "total")
        assert "Valor numérico no válido para 'total'" in exc.value.mensaje


class TestBuscarTerceroPorNit:
    def test_encuentra_por_identificacion(self):
        TerceroFactory(identificacion="900123456", activo=True)
        tercero = _buscar_tercero_por_nit("900123456")
        assert tercero.identificacion == "900123456"

    def test_normaliza_puntos_y_guion(self):
        TerceroFactory(identificacion="900123456", activo=True)
        tercero = _buscar_tercero_por_nit("900.123.456")
        assert tercero.identificacion == "900123456"

    def test_no_existe_lanza_error(self):
        with pytest.raises(ConciliacionDocumentoPortalError) as exc:
            _buscar_tercero_por_nit("999999999")
        assert "No existe tercero activo" in exc.value.mensaje

    def test_no_usa_startswith(self):
        TerceroFactory(identificacion="123456789", activo=True)
        with pytest.raises(ConciliacionDocumentoPortalError):
            _buscar_tercero_por_nit("123")
