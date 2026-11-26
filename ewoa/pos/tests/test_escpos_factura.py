"""
Pruebas unitarias para ticket ESC/POS de factura tirilla POS.
"""

from __future__ import annotations

from types import SimpleNamespace

from ewoa.inventory.constants.documento_constants import (
    PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA,
)
from ewoa.pos.services.escpos_factura import build_escpos_factura_bytes


def test_build_escpos_factura_incluye_items_como_pdf():
    producto = SimpleNamespace(descripcion="Cafe Americano")
    documento = SimpleNamespace(
        prefijo="FV",
        numero_documento=1,
        created_at=None,
        tot_descuento=0,
        tot_valor_iva=0,
        tot_valor_inc=0,
    )
    context = {
        "documento": documento,
        "empresa": {"razon_social": "Test SA", "nit": "900"},
        "adquiriente": {"razon_social": "Cliente", "identificacion": "1"},
        "items": [
            {
                "numero_item": 1,
                "producto": producto,
                "cantidad_fmt": "2,00",
                "unidad_medida_dian_codigo": "UND",
                "cantidad_unidad_dian_fmt": "2,00 (UND)",
                "precio_unitario_fmt": "5.000",
                "impuesto_iva_porcentaje": 19,
                "tot_gran_total_fmt": "10.000",
            }
        ],
        "total_lineas_items": 1,
        "total_cantidad_items_fmt": "2",
        "documento_totales_fmt": {"tot_gran_total": "10.000"},
        "impuestos": [],
        "propina_tirilla": {},
        "titulo_documento_impresion": "Factura de Venta",
        "numero_documento_impresion": "FV-1",
    }
    ticket = build_escpos_factura_bytes(context, width=56)

    assert b"Cafe" in ticket
    assert b"Americano" in ticket
    assert b"Lineas: 1" in ticket
    assert b"Cantidad total: 2" in ticket
    assert b"Cafe" in ticket
    assert b"UND" in ticket
    assert b"19%" in ticket


def test_escpos_factura_incluye_nota_usuario_pie_configurada():
    documento = SimpleNamespace(
        prefijo="FV",
        numero_documento=3,
        created_at=None,
        tot_descuento=0,
        tot_valor_iva=0,
        tot_valor_inc=0,
    )
    context = {
        "documento": documento,
        "empresa": {"razon_social": "Test SA", "nit": "900"},
        "adquiriente": {"razon_social": "Cliente", "identificacion": "1"},
        "items": [],
        "documento_totales_fmt": {"tot_gran_total": "0"},
        "impuestos": [],
        "propina_tirilla": {},
        "titulo_documento_impresion": "Factura de Venta",
        "numero_documento_impresion": "FV-3",
        "nota_usuario_pie": "Vuelva pronto",
        "nota_usuario_encabezado": "Gracias por su compra",
    }
    ticket = build_escpos_factura_bytes(context, width=56)

    assert b"Vuelva pronto" in ticket
    assert b"Gracias por su compra" in ticket


def test_escpos_factura_con_propina_muestra_total_documento():
    producto = SimpleNamespace(descripcion="Item")
    documento = SimpleNamespace(
        prefijo="FV",
        numero_documento=2,
        created_at=None,
        tot_descuento=0,
        tot_valor_iva=0,
        tot_valor_inc=0,
    )
    context = {
        "documento": documento,
        "empresa": {"razon_social": "Test SA", "nit": "900"},
        "adquiriente": {"razon_social": "Cliente", "identificacion": "1"},
        "items": [
            {
                "numero_item": 1,
                "producto": producto,
                "cantidad_fmt": "1",
                "precio_unitario_fmt": "15.000",
                "tot_gran_total_fmt": "15.000",
            }
        ],
        "total_lineas_items": 1,
        "total_cantidad_items_fmt": "1",
        "documento_totales_fmt": {"tot_gran_total": "15.000"},
        "propina_tirilla": {
            "activo": True,
            "subtotal_documento_fmt": "15.000",
            "valor_fmt": "1.500",
            "total_con_propina_fmt": "16.500",
        },
        "titulo_documento_impresion": "Factura de Venta",
        "numero_documento_impresion": "FV-2",
    }
    ticket = build_escpos_factura_bytes(context, width=56)

    assert b"Total documento" in ticket
    assert b"Total a pagar" not in ticket
    assert b"Total" in ticket
    assert b"Propina sugerida" not in ticket


def test_escpos_factura_pie_electronico_sin_duplicar():
    documento = SimpleNamespace(
        prefijo="FV",
        numero_documento=3,
        created_at=None,
        tot_descuento=0,
        tot_valor_iva=0,
        tot_valor_inc=0,
    )
    context = {
        "documento": documento,
        "empresa": {"razon_social": "Test SA", "nit": "900"},
        "adquiriente": {"razon_social": "Cliente", "identificacion": "1"},
        "items": [],
        "documento_totales_fmt": {"tot_gran_total": "0"},
        "propina_tirilla": {},
        "es_documento_electronico": True,
        "es_factura_venta_electronica": True,
        "pie_representacion_impresa": PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA,
        "pie_software_oceanic": (
            "Documento generado por Software Empresarial Oceanic S.A.S."
        ),
        "cufe": "abc",
        "titulo_documento_impresion": "Factura de Venta",
        "numero_documento_impresion": "FV-3",
    }
    ticket = build_escpos_factura_bytes(context, width=56)
    marcador = b"Representacion Grafica de Factura"

    assert ticket.count(marcador) == 1


def test_escpos_responsabilidad_solo_documento_electronico():
    documento = SimpleNamespace(
        prefijo="FV",
        numero_documento=4,
        created_at=None,
        tot_descuento=0,
        tot_valor_iva=0,
        tot_valor_inc=0,
    )
    base = {
        "documento": documento,
        "empresa": {
            "razon_social": "Test SA",
            "nit": "900",
            "responsabilidad": "O-13 - Responsable de IVA",
        },
        "adquiriente": {"razon_social": "Cliente", "identificacion": "1"},
        "items": [],
        "documento_totales_fmt": {"tot_gran_total": "0"},
        "propina_tirilla": {},
        "titulo_documento_impresion": "Factura de Venta",
        "numero_documento_impresion": "FV-4",
    }
    sin_electronico = build_escpos_factura_bytes(
        {**base, "es_documento_electronico": False},
        width=56,
    )
    con_electronico = build_escpos_factura_bytes(
        {**base, "es_documento_electronico": True},
        width=56,
    )

    assert b"Responsabilidad" not in sin_electronico
    assert b"O-13" not in sin_electronico
    assert b"Responsabilidad" in con_electronico
    assert b"O-13" in con_electronico
