"""Esquema formal de terceros."""

from __future__ import annotations

ESQUEMA_TERCERO = {
    "tabla": "com_tercero",
    "descripcion": "Cliente, proveedor o ambos.",
    "campos": [
        {"nombre": "id", "tipo": "integer"},
        {"nombre": "identificacion", "tipo": "texto"},
        {"nombre": "descripcion", "tipo": "texto", "uso": "Razón social"},
        {"nombre": "es_cliente", "tipo": "booleano"},
        {"nombre": "es_proveedor", "tipo": "booleano"},
        {"nombre": "ciudad_id", "tipo": "integer"},
        {"nombre": "vendedor_id", "tipo": "integer"},
        {"nombre": "tipo_identificacion_id", "tipo": "integer"},
        {"nombre": "actividad_economica_id", "tipo": "integer"},
        {"nombre": "forma_de_pago_predeterminada_id", "tipo": "integer"},
    ],
}

TABLAS_RELACIONADAS = [
    {
        "tabla": "com_ciudad",
        "relacion": "tercero.ciudad",
        "campos_utiles": ["descripcion"],
    },
    {
        "tabla": "com_vendedores",
        "relacion": "tercero.vendedor",
        "campos_utiles": ["nombre", "porcentaje_comision"],
    },
]

CONSULTAS_SUGERIDAS = [
    "Buscar por identificación o razón social.",
    "Filtrar clientes por ciudad o vendedor.",
    "Vista 360° con obtener_tercero(incluir_resumen=true).",
]

ESQUEMA_COMPLETO = {
    "tercero": ESQUEMA_TERCERO,
    "tablas_relacionadas": TABLAS_RELACIONADAS,
    "consultas_avanzadas": CONSULTAS_SUGERIDAS,
    "tools_recomendados": [
        "buscar_terceros",
        "obtener_tercero",
        "analizar_terceros",
        "consultar_cartera",
    ],
}
