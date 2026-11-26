"""Tests del parser y matching de extracto bancario CxC."""

from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from ewoa.cxc.services.extracto_bancario_matching_service import (
    ExtractoBancarioMatchingService,
    MatchResult,
    _normalizar_valor,
)
from ewoa.cxc.services.extracto_bancario_parser_service import (
    ExtractoBancarioParserService,
    _parse_monto_str,
)


class TestParseMonto:
    def test_formato_colombiano(self):
        assert _parse_monto_str("1.234,56") == Decimal("1234.56")

    def test_formato_us(self):
        assert _parse_monto_str("1,234.56") == Decimal("1234.56")

    def test_con_simbolo_peso(self):
        assert _parse_monto_str("$ 500,00") == Decimal("500.00")


class TestParseExcel:
    def _wb_bytes(self, rows):
        wb = Workbook()
        ws = wb.active
        for row in rows:
            ws.append(row)
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf

    def test_extrae_creditos(self):
        buf = self._wb_bytes(
            [
                ["Fecha", "Descripción", "Débito", "Crédito"],
                ["2026-04-10", "Consignación cliente A", 0, 100000],
                ["2026-04-11", "Retiro cajero", 50000, 0],
                ["2026-04-12", "Abono cliente B", "", 250000.50],
            ]
        )

        class FakeFile:
            name = "extracto.xlsx"

            def read(self):
                return buf.read()

            def seek(self, pos):
                buf.seek(pos)

        movs = ExtractoBancarioParserService._parse_excel(FakeFile())
        assert len(movs) == 2
        assert movs[0].fecha == date(2026, 4, 10)
        assert movs[0].valor == Decimal("100000")
        assert movs[1].valor == Decimal("250000.5")

    def test_sin_creditos_falla(self):
        buf = self._wb_bytes(
            [
                ["Fecha", "Descripción", "Débito", "Crédito"],
                ["2026-04-10", "Retiro", 100, 0],
            ]
        )

        class FakeFile:
            name = "extracto.xlsx"

            def read(self):
                return buf.read()

            def seek(self, pos):
                buf.seek(pos)

        from ewoa.cxc.errors.errores_extracto_bancario import (
            ExtractoBancarioArchivoError,
        )

        with pytest.raises(ExtractoBancarioArchivoError):
            ExtractoBancarioParserService._parse_excel(FakeFile())


class TestNormalizarValor:
    def test_redondea_centavos(self):
        assert _normalizar_valor(Decimal("100.006")) == Decimal("100.01")


class TestMatchingLogica:
    def test_estados_definidos(self):
        assert ExtractoBancarioMatchingService.ESTADO_PROPUESTA == "propuesta"
        assert ExtractoBancarioMatchingService.ESTADO_AMBIGUA == "ambigua"
        assert (
            ExtractoBancarioMatchingService.ESTADO_SIN_COINCIDENCIA
            == "sin_coincidencia"
        )

    def test_match_result_dataclass(self):
        r = MatchResult(estado="propuesta", documento_cxc_id=1, candidatos=[])
        assert r.documento_cxc_id == 1
