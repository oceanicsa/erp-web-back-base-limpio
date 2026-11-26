"""
Tests unitarios de costo promedio en Saldos Detallado (sin BD).
"""

# pylint: disable=protected-access

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from ewoa.inventory.services.saldos_detallado_service import SaldosDetalladoService


def test_costo_promedio_reporte_cero_si_producto_sin_costo_ultimo():
    unitario, total = SaldosDetalladoService._costo_promedio_reporte(
        saldo=Decimal("10"),
        costo_total_inventario=Decimal("535000"),
        costo_ultimo_producto=Decimal("0"),
    )
    assert unitario == Decimal("0")
    assert total == Decimal("0")


def test_costo_promedio_reporte_calcula_cuando_hay_costo_ultimo():
    unitario, total = SaldosDetalladoService._costo_promedio_reporte(
        saldo=Decimal("10"),
        costo_total_inventario=Decimal("80000"),
        costo_ultimo_producto=Decimal("8000"),
    )
    assert unitario == Decimal("8000")
    assert total == Decimal("80000")


def test_costo_promedio_reporte_saldo_cero_no_divide():
    unitario, total = SaldosDetalladoService._costo_promedio_reporte(
        saldo=Decimal("0"),
        costo_total_inventario=Decimal("1000"),
        costo_ultimo_producto=Decimal("5"),
    )
    assert unitario == Decimal("0")
    assert total == Decimal("1000")


def test_margen_utilidad_pct_sin_precio_venta():
    producto = SimpleNamespace(precio_venta_export=Decimal("0"))
    assert SaldosDetalladoService._margen_utilidad_pct(producto, Decimal("100")) is None


def test_margen_utilidad_pct_formula_sin_iva():
    producto = SimpleNamespace(precio_venta_export=Decimal("200"))
    margen = SaldosDetalladoService._margen_utilidad_pct(producto, Decimal("50"))
    assert margen == 75.0


def test_construir_datos_incluye_stock_con_costo_promedio_cero():
    """
    Saldo > 0 con costo 0 debe listarse; solo incluir_sin_existencias filtra.
    """
    bodega = SimpleNamespace(id=5, prefijo="B01", descripcion="Bodega 1")
    producto = SimpleNamespace(
        id=1,
        codigo="P001",
        descripcion="Prod",
        referencia="",
        unidad_medida=SimpleNamespace(codigo="UND"),
        precio_venta_export=Decimal("100"),
    )
    saldo_cero_costo = {
        "saldo": Decimal("5"),
        "costo_unitario": Decimal("0"),
        "costo_total": Decimal("0"),
    }

    with patch.object(
        SaldosDetalladoService,
        "_calcular_saldo_a_fecha",
        return_value=saldo_cero_costo,
    ):
        bodegas_data, _, _ = SaldosDetalladoService._construir_datos_por_bodega(
            [bodega],
            [producto],
            date(2026, 10, 15),
            True,
            "costo_promedio",
            incluir_sin_existencias=False,
            incluir_costos=True,
        )

    assert len(bodegas_data) == 1
    assert len(bodegas_data[0]["productos"]) == 1
    assert bodegas_data[0]["productos"][0]["costo_unitario"] == 0.0
