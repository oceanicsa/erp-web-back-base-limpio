"""Tests unitarios del parser de extracto bancario."""

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from ewoa.cxc.errors.errores_extracto_bancario import ExtractoBancarioArchivoError
from ewoa.cxc.services.extracto_bancario_parser_service import (
    ExtractoBancarioParserService,
    MovimientoExtractoRaw,
    _parse_monto_str,
)
from ewoa.cxc.tests.conftest import FakeUpload, fake_excel_file


class TestParseMontoStr:
    def test_vacio_retorna_none(self):
        assert _parse_monto_str("") is None
        assert _parse_monto_str("   ") is None

    def test_cero_retorna_none(self):
        assert _parse_monto_str("0") is None
        assert _parse_monto_str("0,00") is None

    def test_formato_colombiano(self):
        assert _parse_monto_str("1.234,56") == Decimal("1234.56")

    def test_formato_us(self):
        assert _parse_monto_str("1,234.56") == Decimal("1234.56")

    def test_con_simbolo_peso(self):
        assert _parse_monto_str("$ 500,00") == Decimal("500.00")

    def test_entero_simple(self):
        assert _parse_monto_str("100000") == Decimal("100000")

    def test_invalido_retorna_none(self):
        assert _parse_monto_str("abc") is None


class TestParseLineasTexto:
    def test_credito_con_fecha_y_abono(self):
        lineas = [
            "10/04/2026 CONSIGNACION CLIENTE ABC 1.000.000,00",
            "11/04/2026 RETIRO CAJERO 50.000,00",
        ]
        movs = ExtractoBancarioParserService._parse_lineas_texto(lineas)
        assert len(movs) == 1
        assert movs[0].fecha == date(2026, 4, 10)
        assert movs[0].valor == Decimal("1000000.00")

    def test_fecha_iso_en_linea(self):
        lineas = ["2026-04-15 ABONO RECIBIDO 250,50"]
        movs = ExtractoBancarioParserService._parse_lineas_texto(lineas)
        assert len(movs) == 1
        assert movs[0].fecha == date(2026, 4, 15)

    def test_sin_creditos_lanza_error(self):
        lineas = ["11/04/2026 DEBITO COMISION 10.000,00"]
        with pytest.raises(ExtractoBancarioArchivoError):
            ExtractoBancarioParserService._parse_lineas_texto(lineas)


class TestParseExcel:
    def test_extrae_creditos_columnas_estandar(self):
        f = fake_excel_file(
            [
                ["Fecha", "Descripción", "Débito", "Crédito"],
                ["2026-04-10", "Consignación cliente A", 0, 100000],
                ["2026-04-11", "Retiro cajero", 50000, 0],
                ["2026-04-12", "Abono cliente B", "", 250000.50],
            ]
        )
        movs = ExtractoBancarioParserService._parse_excel(f)
        assert len(movs) == 2
        assert movs[0].fecha == date(2026, 4, 10)
        assert movs[0].valor == Decimal("100000")
        assert movs[1].valor == Decimal("250000.5")

    def test_columnas_tipo_valor(self):
        f = fake_excel_file(
            [
                ["Fecha", "Descripción", "Valor", "Tipo"],
                ["2026-05-01", "Ingreso", 50000, "C"],
                ["2026-05-02", "Egreso", 1000, "D"],
            ]
        )
        movs = ExtractoBancarioParserService._parse_excel(f)
        assert len(movs) == 1
        assert movs[0].valor == Decimal("50000")

    def test_sin_columna_fecha_falla(self):
        f = fake_excel_file([["Monto", "Crédito"], [100, 200]])
        with pytest.raises(ExtractoBancarioArchivoError) as exc:
            ExtractoBancarioParserService._parse_excel(f)
        assert "Fecha" in exc.value.detail["message"]

    def test_excel_vacio_falla(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["Fecha"])
        buf = BytesIO()
        wb.save(buf)
        f = FakeUpload("vacio.xlsx", buf.getvalue())
        with pytest.raises(ExtractoBancarioArchivoError):
            ExtractoBancarioParserService._parse_excel(f)

    def test_solo_debitos_falla(self):
        f = fake_excel_file(
            [
                ["Fecha", "Descripción", "Débito", "Crédito"],
                ["2026-04-10", "Retiro", 100, 0],
            ]
        )
        with pytest.raises(ExtractoBancarioArchivoError):
            ExtractoBancarioParserService._parse_excel(f)

    def test_fecha_datetime_excel(self):
        f = fake_excel_file(
            [
                ["Fecha", "Crédito"],
                [datetime(2026, 6, 1), 100],
            ]
        )
        movs = ExtractoBancarioParserService._parse_excel(f)
        assert movs[0].fecha == date(2026, 6, 1)


class TestParseEntrada:
    def test_formato_no_soportado(self):
        f = FakeUpload("archivo.csv", b"a,b,c")
        with pytest.raises(ExtractoBancarioArchivoError):
            ExtractoBancarioParserService.parse(f)

    def test_excel_retorna_uso_vision_false(self):
        f = fake_excel_file(
            [
                ["Fecha", "Crédito"],
                ["2026-04-10", 100],
            ]
        )
        tipo, movs, uso_vision, advertencia = ExtractoBancarioParserService.parse(f)
        assert tipo == "xlsx"
        assert len(movs) == 1
        assert uso_vision is False
        assert advertencia is None

    def test_parse_pdf_con_texto_mock(self, monkeypatch):
        monkeypatch.setattr(
            ExtractoBancarioParserService,
            "_extraer_texto_pdf",
            lambda _a: (
                ["10/04/2026 CREDITO ABONO 500,00"],
                "10/04/2026 CREDITO ABONO 500,00",
            ),
        )
        movs, uso_vision, advertencia = ExtractoBancarioParserService._parse_pdf(
            FakeUpload("e.pdf", b"x")
        )
        assert uso_vision is False
        assert advertencia is None
        assert len(movs) == 1
        assert movs[0].valor == Decimal("500.00")

    def test_parse_pdf_fallback_vision_mock(self, monkeypatch):
        monkeypatch.setattr(
            ExtractoBancarioParserService,
            "_extraer_texto_pdf",
            lambda _a: ([], ""),
        )
        monkeypatch.setattr(
            ExtractoBancarioParserService,
            "_parse_pdf_con_vision",
            lambda _a, **kw: (
                [MovimientoExtractoRaw(1, date(2026, 4, 10), Decimal("100"), "IA")],
                "PDF largo",
            ),
        )
        movs, uso_vision, advertencia = ExtractoBancarioParserService._parse_pdf(
            FakeUpload("e.pdf", b"x")
        )
        assert uso_vision is True
        assert movs[0].descripcion == "IA"
        assert advertencia == "PDF largo"


class TestAdvertenciaPaginasPdf:
    def test_sin_advertencia_si_caben_todas(self):
        assert ExtractoBancarioParserService._advertencia_paginas_pdf(3, 3) is None

    def test_advertencia_si_hay_paginas_sin_procesar(self):
        advertencia = ExtractoBancarioParserService._advertencia_paginas_pdf(8, 5)
        assert advertencia is not None
        assert "8 páginas" in advertencia
        assert "5" in advertencia


class TestParseFechaCelda:
    def test_date_nativo(self):
        assert ExtractoBancarioParserService._parse_fecha_celda(
            date(2026, 3, 5)
        ) == date(2026, 3, 5)

    def test_datetime_nativo(self):
        assert ExtractoBancarioParserService._parse_fecha_celda(
            datetime(2026, 3, 5, 12, 0)
        ) == date(2026, 3, 5)

    def test_string_iso(self):
        assert ExtractoBancarioParserService._parse_fecha_celda("2026-03-05") == date(
            2026, 3, 5
        )

    def test_none(self):
        assert ExtractoBancarioParserService._parse_fecha_celda(None) is None

    def test_formato_dia_mes(self):
        assert ExtractoBancarioParserService._parse_fecha_celda(
            "1/01", anio_default=2026
        ) == date(2026, 1, 1)
        assert ExtractoBancarioParserService._parse_fecha_celda(
            "15/01", anio_default=2026
        ) == date(2026, 1, 15)

    def test_formato_mes_abreviado(self):
        assert ExtractoBancarioParserService._parse_fecha_celda("Ene 2/26") == date(
            2026, 1, 2
        )
        assert ExtractoBancarioParserService._parse_fecha_celda("Feb 15/2026") == date(
            2026, 2, 15
        )


class TestFiltroDebitos:
    def test_descripcion_pago_interbanc_es_debito(self):
        assert ExtractoBancarioParserService._es_descripcion_debito(
            "PAGO INTERBANC ENERGREEN SOLUT"
        )

    def test_descripcion_consignacion_no_es_debito(self):
        assert not ExtractoBancarioParserService._es_descripcion_debito(
            "CONSIGNACION CORRESPONDAL"
        )


class TestParseExcelBancolombia:
    def test_excel_con_encabezado_desplazado(self):
        wb = Workbook()
        ws = wb.active
        # Metadatos superiores
        ws.append(["SOFTWARE EMPRESARIAL OCEANIC S.A.S"])
        ws.append(["ESTADO DE CUENTA DESDE: 2025/12/31 HASTA: 2026/01/31"])
        ws.append(["RESUMEN"])
        ws.append(["SALDO ANTERIOR", 5000000])
        ws.append([])
        # Fila de encabezados en fila 6
        ws.append(["FECHA", "DESCRIPCIÓN", "SUCURSAL", "DCTO.", "VALOR", "SALDO"])
        # Datos
        ws.append(["1/01", "TRANSFERENCIA DESDE NEQUI", "", 130000, None, 5130000])
        ws.append(["2/01", "CONSIG LOCAL CAJ", "", 107000, None, 5237000])
        ws.append(["2/01", "COMISION RETIRO", "", -15000, None, 5222000])

        bio = BytesIO()
        wb.save(bio)
        bio.seek(0)

        movs = ExtractoBancarioParserService._parse_excel(
            FakeUpload("extracto.xlsx", bio.getvalue())
        )
        assert len(movs) == 2
        assert movs[0].fecha == date(2026, 1, 1)
        assert movs[0].valor == Decimal("130000")
        assert movs[1].fecha == date(2026, 1, 2)
        assert movs[1].valor == Decimal("107000")

    def test_excluye_pago_interbanc_debito(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["FECHA", "DESCRIPCIÓN", "SUCURSAL", "DCTO.", "VALOR", "SALDO"])
        ws.append(["3/01", "PAGO INTERBANC ENERGREEN SOLUT", "", 250900, None, 5000000])
        ws.append(["4/01", "CONSIGNACION CLIENTE", "", 100000, None, 5100000])
        bio = BytesIO()
        wb.save(bio)
        bio.seek(0)
        movs = ExtractoBancarioParserService._parse_excel(
            FakeUpload("extracto.xlsx", bio.getvalue())
        )
        assert len(movs) == 1
        assert movs[0].valor == Decimal("100000")

    def test_fecha_invalida_mensaje_especifico(self):
        f = fake_excel_file(
            [
                ["Fecha", "Crédito"],
                ["fecha-mala", 100000],
                ["otra-mala", 200000],
            ]
        )
        with pytest.raises(ExtractoBancarioArchivoError) as exc:
            ExtractoBancarioParserService._parse_excel(f)
        assert "fecha" in exc.value.detail["message"].lower()
