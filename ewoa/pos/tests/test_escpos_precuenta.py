"""Pruebas unitarias para ticket ESC/POS de precuenta POS."""

from __future__ import annotations

import base64
from io import BytesIO

from ewoa.pos.services.escpos_image import escpos_raster_from_base64
from ewoa.pos.services.escpos_precuenta import (
    _fmt_numero_escpos,
    build_escpos_precuenta_bytes,
)


def _logo_png_base64(width: int = 32, height: int = 32) -> str:
    from PIL import Image

    img = Image.new("RGB", (width, height), (0, 0, 0))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _payload_base(**overrides):
    payload = {
        "cabecera": {
            "empresa": "PINEDA ALZATE ORLANDO",
            "nit": "10.121.823",
            "almacen": "Principal",
            "vendedor": "Samuel Largo Martinez",
            "mesa": "AS3",
            "tipo_documento": "FEP",
            "prefijo": "PR",
            "numero": "14",
            "fecha": "09/06/2026",
            "hora": "17:07:36",
            "anulado": False,
        },
        "cliente": {
            "nombre": "consumidor final",
            "nit": "222222222222-7",
        },
        "items": [
            {
                "codigo": "4242342",
                "descripcion": "23423423",
                "cantidad_fmt": "1,00",
                "precio_unitario_fmt": "0,00",
                "total_fmt": "0,00",
                "descuento_porcentaje": 0,
                "descuento_valor": 0,
            }
        ],
        "resumen_items": {"cantidad_items": 1, "total_unidades_fmt": "1"},
        "impuestos": {
            "iva_por_tarifa": [],
            "iva": {"valor": 0},
            "inc": {"valor": 0},
            "ibua": {"valor": 0},
            "icui": {"valor": 0},
        },
        "totales": {
            "total_documento_fmt": "0,00",
            "descuento": 0,
            "propina_porcentaje": 0,
            "total_inc_propina_fmt": "0,00",
        },
    }
    payload.update(overrides)
    return payload


def test_build_escpos_precuenta_bytes_formato_tirilla_pdf():
    ticket = build_escpos_precuenta_bytes(_payload_base(), width=48)

    assert isinstance(ticket, bytes)
    assert ticket.startswith(b"\x1b@")
    assert b"Precuenta" in ticket
    assert b"PINEDA ALZATE ORLANDO" in ticket
    assert b"Nit: 10.121.823" in ticket
    assert b"Almacen:" in ticket
    assert b"Cliente:" in ticket
    assert b"consumidor final" in ticket
    assert b"Nit o CC:" in ticket
    assert b"222222222222-7" in ticket
    assert b"23423423" in ticket
    assert b"Cantidad de items: 1" in ticket
    assert b"Total a pagar" in ticket
    assert b"OCEANICSA" in ticket
    assert ticket.endswith(b"\x1dV\x00")


def test_fmt_numero_escpos_quita_decimales_cero():
    assert _fmt_numero_escpos("10.500,00") == "10.500"
    assert _fmt_numero_escpos("10.000.000,00") == "10.000.000"
    assert _fmt_numero_escpos("1.234,50") == "1.234,50"
    assert _fmt_numero_escpos(10000000) == "10.000.000"


def test_build_escpos_precuenta_bytes_sin_decimales_cero():
    payload = _payload_base(
        items=[
            {
                "descripcion": "Producto caro",
                "cantidad_fmt": "2",
                "precio_unitario_fmt": "5.000.000,00",
                "total_fmt": "10.000.000,00",
                "descuento_porcentaje": 0,
                "descuento_valor": 0,
            }
        ],
        totales={
            "total_documento_fmt": "10.000.000,00",
            "descuento": 0,
            "propina_porcentaje": 0,
            "total_inc_propina_fmt": "10.000.000,00",
        },
    )
    ticket = build_escpos_precuenta_bytes(payload, width=48)
    text = ticket.decode("latin-1", errors="replace")

    assert "5.000.000" in text
    assert "10.000.000" in text
    assert ",00" not in text


def test_escpos_raster_from_base64_genera_gs_v0():
    raster = escpos_raster_from_base64(
        _logo_png_base64(),
        mime_type="image/png",
        max_width_px=200,
        max_height_px=120,
    )
    assert raster is not None
    assert b"\x1dv0\x00" in raster


def test_build_escpos_precuenta_bytes_incluye_logo():
    logo_b64 = _logo_png_base64()
    ticket = build_escpos_precuenta_bytes(
        _payload_base(logo_base64=logo_b64, logo_mime_type="image/png"),
        width=48,
    )
    assert b"\x1dv0\x00" in ticket
    assert b"PINEDA ALZATE ORLANDO" in ticket


def test_build_escpos_precuenta_bytes_incluye_propina_sugerida():
    payload = _payload_base(
        totales={
            "total_documento_fmt": "100.000,00",
            "descuento": 0,
            "propina_porcentaje": 10,
            "propina_valor": 10000,
            "propina_valor_fmt": "10.000,00",
            "propina_sugerida": True,
            "total_inc_propina_fmt": "110.000,00",
        },
    )
    ticket = build_escpos_precuenta_bytes(payload, width=48)
    text = ticket.decode("latin-1", errors="replace")

    assert "Propina 10%" in text
    assert "10.000" in text
    assert "110.000" in text
    assert "Ley 1935 de 2018" in text


def test_build_escpos_precuenta_bytes_marca_anulado():
    payload = _payload_base(
        cabecera={
            **_payload_base()["cabecera"],
            "anulado": True,
        },
        items=[],
        resumen_items={"cantidad_items": 0, "total_unidades_fmt": "0"},
    )

    ticket = build_escpos_precuenta_bytes(payload, width=48)

    assert b"Anulado" in ticket
    assert b"No hay productos" in ticket
