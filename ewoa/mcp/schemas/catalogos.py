"""Esquema formal de catálogos auxiliares."""

from __future__ import annotations

ESQUEMA_FORMA_PAGO = {
    "tabla": "ine_forma_de_pago",
    "campos": [
        {"nombre": "id", "tipo": "integer"},
        {"nombre": "descripcion", "tipo": "texto"},
        {"nombre": "para_ventas", "tipo": "booleano"},
        {"nombre": "para_compras", "tipo": "booleano"},
        {"nombre": "metodo_pago_dian", "tipo": "enum"},
    ],
}

ESQUEMA_VENDEDOR = {
    "tabla": "com_vendedores",
    "campos": [
        {"nombre": "id", "tipo": "integer"},
        {"nombre": "nombre", "tipo": "texto"},
        {"nombre": "identificacion", "tipo": "texto"},
        {"nombre": "porcentaje_comision", "tipo": "decimal"},
    ],
}

ESQUEMA_COMPLETO = {
    "forma_pago": ESQUEMA_FORMA_PAGO,
    "vendedor": ESQUEMA_VENDEDOR,
    "tools_recomendados": [
        "listar_formas_pago",
        "listar_vendedores",
        "analizar_formas_pago",
        "analizar_vendedores",
    ],
}
