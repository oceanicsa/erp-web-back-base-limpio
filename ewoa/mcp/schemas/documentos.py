"""Esquema formal de documentos de inventario."""

from __future__ import annotations

ESQUEMA_DOCUMENTO = {
    "tabla": "ine_documento",
    "descripcion": "Factura, nota u otro documento cerrado.",
    "campos": [
        {"nombre": "id", "tipo": "integer"},
        {"nombre": "prefijo", "tipo": "texto"},
        {"nombre": "numero_documento", "tipo": "integer"},
        {"nombre": "fecha", "tipo": "fecha"},
        {"nombre": "tercero_id", "tipo": "integer"},
        {"nombre": "vendedor_id", "tipo": "integer"},
        {"nombre": "forma_de_pago_id", "tipo": "integer"},
        {"nombre": "tot_gran_total", "tipo": "decimal"},
        {"nombre": "estado_pago", "tipo": "enum"},
        {"nombre": "anulado", "tipo": "booleano"},
    ],
}

TABLAS_RELACIONADAS = [
    {
        "tabla": "ine_documento_item",
        "relacion": "documento.documentos_items",
        "campos_utiles": [
            "producto_id",
            "cantidad",
            "precio_unitario",
            "precio_total",
            "costo_unitario",
            "costo_total",
        ],
    },
    {
        "tabla": "ine_documento_electronico",
        "relacion": "documento.documentos_electronicos",
        "campos_utiles": ["estado_envio"],
    },
]

ESQUEMA_COMPLETO = {
    "documento": ESQUEMA_DOCUMENTO,
    "tablas_relacionadas": TABLAS_RELACIONADAS,
    "tools_recomendados": [
        "consultar_facturas",
        "obtener_factura",
        "analizar_documentos",
        "analizar_formas_pago",
    ],
}
