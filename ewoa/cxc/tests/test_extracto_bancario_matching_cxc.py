"""Tests de matching extracto bancario vs cartera CxC."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.cxc.models import DocumentoCxc, SaldoCxc
from ewoa.cxc.services.extracto_bancario_matching_service import (
    ExtractoBancarioMatchingService,
    MatchResult,
    _normalizar_valor,
)
from ewoa.cxc.services.extracto_bancario_parser_service import MovimientoExtractoRaw
from ewoa.cxc.tests.conftest import crear_factura_cxc_pendiente
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)


class TestNormalizarValor:
    def test_redondea_centavos(self):
        assert _normalizar_valor(Decimal("100.006")) == Decimal("100.01")

    def test_mantiene_exacto(self):
        assert _normalizar_valor(Decimal("100.00")) == Decimal("100.00")


class TestMatchearMovimientos:
    @pytest.mark.django_db
    def test_lista_vacia(self):
        assert ExtractoBancarioMatchingService.matchear_movimientos([]) == []

    @pytest.mark.django_db
    def test_propuesta_unica_fecha_y_valor(self):
        fecha = date(2026, 4, 10)
        _, doc_cxc = crear_factura_cxc_pendiente(
            fecha=fecha, saldo=Decimal("100000"), numero=10
        )
        movs = [
            MovimientoExtractoRaw(1, fecha, Decimal("100000"), "Abono"),
        ]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert len(resultados) == 1
        assert resultados[0].estado == ExtractoBancarioMatchingService.ESTADO_PROPUESTA
        assert resultados[0].documento_cxc_id == doc_cxc.id
        assert len(resultados[0].candidatos) == 1

    @pytest.mark.django_db
    def test_sin_coincidencia_valor_distinto(self):
        fecha = date(2026, 4, 10)
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("100000"))
        movs = [MovimientoExtractoRaw(1, fecha, Decimal("99999"), "Abono")]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert (
            resultados[0].estado
            == ExtractoBancarioMatchingService.ESTADO_SIN_COINCIDENCIA
        )
        assert resultados[0].documento_cxc_id is None

    @pytest.mark.django_db
    def test_sin_coincidencia_fecha_distinta(self):
        crear_factura_cxc_pendiente(fecha=date(2026, 4, 10), saldo=Decimal("100000"))
        movs = [MovimientoExtractoRaw(1, date(2026, 4, 11), Decimal("100000"), "Abono")]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert (
            resultados[0].estado
            == ExtractoBancarioMatchingService.ESTADO_SIN_COINCIDENCIA
        )

    @pytest.mark.django_db
    def test_ambigua_dos_facturas_misma_fecha_y_valor(self):
        fecha = date(2026, 4, 15)
        crear_factura_cxc_pendiente(
            fecha=fecha, saldo=Decimal("50000"), prefijo="FV", numero=1
        )
        crear_factura_cxc_pendiente(
            fecha=fecha, saldo=Decimal("50000"), prefijo="FV", numero=2
        )
        movs = [MovimientoExtractoRaw(1, fecha, Decimal("50000"), "Pago")]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert resultados[0].estado == ExtractoBancarioMatchingService.ESTADO_AMBIGUA
        assert resultados[0].documento_cxc_id is None
        assert len(resultados[0].candidatos) == 2

    @pytest.mark.django_db
    def test_multiples_movimientos_mezclados(self):
        fecha = date(2026, 5, 1)
        _, doc1 = crear_factura_cxc_pendiente(
            fecha=fecha, saldo=Decimal("100"), numero=1
        )
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("200"), numero=2)
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("200"), numero=3)
        movs = [
            MovimientoExtractoRaw(1, fecha, Decimal("100"), "A"),
            MovimientoExtractoRaw(2, fecha, Decimal("200"), "B"),
            MovimientoExtractoRaw(3, date(2026, 5, 2), Decimal("999"), "C"),
        ]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert resultados[0].estado == ExtractoBancarioMatchingService.ESTADO_PROPUESTA
        assert resultados[0].documento_cxc_id == doc1.id
        assert resultados[1].estado == ExtractoBancarioMatchingService.ESTADO_AMBIGUA
        assert (
            resultados[2].estado
            == ExtractoBancarioMatchingService.ESTADO_SIN_COINCIDENCIA
        )

    @pytest.mark.django_db
    def test_dos_movimientos_misma_factura_solo_una_propuesta(self):
        fecha = date(2026, 4, 10)
        _, doc_cxc = crear_factura_cxc_pendiente(
            fecha=fecha, saldo=Decimal("50000"), numero=20
        )
        movs = [
            MovimientoExtractoRaw(1, fecha, Decimal("50000"), "Pago 1"),
            MovimientoExtractoRaw(2, fecha, Decimal("50000"), "Pago 2"),
        ]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert len(resultados) == 2
        assert resultados[0].estado == ExtractoBancarioMatchingService.ESTADO_PROPUESTA
        assert resultados[0].documento_cxc_id == doc_cxc.id
        assert (
            resultados[1].estado
            == ExtractoBancarioMatchingService.ESTADO_SIN_COINCIDENCIA
        )
        assert resultados[1].documento_cxc_id is None

    @pytest.mark.django_db
    def test_candidato_incluye_label(self):
        fecha = date(2026, 4, 20)
        crear_factura_cxc_pendiente(fecha=fecha, saldo=Decimal("75000"))
        movs = [MovimientoExtractoRaw(1, fecha, Decimal("75000"), "X")]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert "label" in resultados[0].candidatos[0]
        assert "FV" in resultados[0].candidatos[0]["label"]

    @pytest.mark.django_db
    def test_factura_sin_saldo_no_matchea(self):
        fecha = date(2026, 4, 10)
        tercero = TerceroFactory(activo=True)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
        forma = FormaDePagoFactory()
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            forma_de_pago=forma,
            fecha=fecha,
            anulado=False,
        )
        DocumentoCxc.objects.create(
            documento=doc,
            forma_de_pago=forma,
            fecha_vencimiento=fecha,
            valor_factura=Decimal("100"),
            saldo=Decimal("0"),
        )
        SaldoCxc.objects.create(
            anio=fecha.year, mes=fecha.month, documento=doc, saldo=Decimal("0")
        )
        movs = [MovimientoExtractoRaw(1, fecha, Decimal("100"), "Pago")]
        resultados = ExtractoBancarioMatchingService.matchear_movimientos(movs)
        assert (
            resultados[0].estado
            == ExtractoBancarioMatchingService.ESTADO_SIN_COINCIDENCIA
        )


class TestMatchResult:
    def test_dataclass(self):
        r = MatchResult(estado="propuesta", documento_cxc_id=1, candidatos=[])
        assert r.documento_cxc_id == 1
