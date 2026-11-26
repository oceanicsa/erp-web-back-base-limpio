"""Esquema de existencias (SaldoProducto)."""

from __future__ import annotations

ESQUEMA_SALDO = {
    "tabla": "ine_saldo_producto",
    "descripcion": "Saldo mensual por producto y bodega.",
    "campos": [
        {"nombre": "anio", "tipo": "integer"},
        {"nombre": "mes", "tipo": "integer"},
        {"nombre": "producto_id", "tipo": "integer"},
        {"nombre": "bodega_id", "tipo": "integer"},
        {"nombre": "saldo_total", "tipo": "decimal"},
        {"nombre": "costo_total", "tipo": "decimal"},
        {"nombre": "ultimo_costo", "tipo": "decimal"},
    ],
}

ESQUEMA_COMPLETO = {
    "saldo_producto": ESQUEMA_SALDO,
    "nota": "Se consulta el último periodo (max anio/mes) disponible.",
    "tools_recomendados": ["consultar_existencias", "obtener_producto"],
}
