"""
Pruebas unitarias para ticket ESC/POS de comanda POS.
"""

from __future__ import annotations

from decimal import Decimal

from ewoa.pos.services.escpos_cash_drawer import build_escpos_cash_drawer_kick_bytes
from ewoa.pos.services.escpos_comanda import build_escpos_comanda_bytes


def test_build_escpos_comanda_bytes_sin_monedero_y_con_corte():
    ticket = build_escpos_comanda_bytes(
        titulo="Pedido general",
        mesa="6",
        documento_ref="FEP 01-115",
        impreso_en="03/07/2026 10:38",
        lineas=[
            {
                "cantidad": Decimal("1"),
                "nombre": "3 CORDILLERAS ROSADA",
                "observacion": None,
            }
        ],
    )

    assert isinstance(ticket, bytes)
    assert ticket.startswith(b"\x1b@")
    assert b"Pedido general" in ticket
    assert b"Mesa: 6" in ticket
    assert b"Seccion:" not in ticket
    assert b"3 CORDILLERAS ROSADA" in ticket


def test_build_escpos_comanda_bytes_incluye_seccion_restaurante_si_aplica():
    ticket = build_escpos_comanda_bytes(
        titulo="Pedido cocina",
        mesa="12",
        documento_ref="FEP 01-115",
        impreso_en="03/07/2026 10:38",
        lineas=[{"cantidad": Decimal("1"), "nombre": "Hamburguesa"}],
        seccion_restaurante="Terraza",
    )
    assert b"Seccion: Terraza" in ticket
    assert build_escpos_cash_drawer_kick_bytes() not in ticket
    assert b"\x1b\x70" not in ticket
    assert ticket.endswith(b"\x1dV\x00")
