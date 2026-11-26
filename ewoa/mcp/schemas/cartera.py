"""Esquema formal de cartera CxC/CxP."""

from __future__ import annotations

ESQUEMA_CXC = {
    "tabla": "cpe_documento_cxc",
    "descripcion": "Saldo pendiente por cobrar a un cliente.",
    "campos": [
        {"nombre": "saldo", "tipo": "decimal"},
        {"nombre": "valor_factura", "tipo": "decimal"},
        {"nombre": "fecha_vencimiento", "tipo": "fecha"},
        {"nombre": "documento_id", "tipo": "integer"},
    ],
}

ESQUEMA_CXP = {
    "tabla": "cpp_documento_cxp",
    "descripcion": "Obligación pendiente con un proveedor.",
    "campos": [
        {"nombre": "saldo", "tipo": "decimal"},
        {"nombre": "valor_obligacion", "tipo": "decimal"},
        {"nombre": "fecha_vencimiento", "tipo": "fecha"},
        {"nombre": "documento_id", "tipo": "integer"},
    ],
}

ESQUEMA_COMPLETO = {
    "cxc": ESQUEMA_CXC,
    "cxp": ESQUEMA_CXP,
    "limitacion": (
        "Los saldos reflejan el estado actual. fecha_corte filtra vencimiento, "
        "no reconstruye saldo histórico sin snapshot en cpe_saldo_cxc/cpp."
    ),
    "tools_recomendados": [
        "consultar_cartera",
        "analizar_cartera",
        "obtener_tercero",
    ],
}
