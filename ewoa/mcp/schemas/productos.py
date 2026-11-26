"""Esquema ampliado del catálogo de productos y tablas relacionadas."""

from __future__ import annotations

ESQUEMA_PRODUCTO_PRINCIPAL = {
    "tabla": "inp_producto",
    "descripcion": "Producto o servicio del catálogo.",
    "campos": [
        {"nombre": "id", "tipo": "integer", "uso": "Identificador interno"},
        {"nombre": "codigo", "tipo": "texto", "uso": "Código único del producto"},
        {"nombre": "descripcion", "tipo": "texto", "uso": "Nombre comercial"},
        {"nombre": "referencia", "tipo": "texto", "uso": "Referencia del fabricante"},
        {"nombre": "detalles", "tipo": "texto", "uso": "Descripción extendida"},
        {"nombre": "activo", "tipo": "booleano", "uso": "Si está habilitado"},
        {
            "nombre": "maneja_existencias",
            "tipo": "booleano",
            "uso": "Control de inventario",
        },
        {
            "nombre": "usar_en_facturacion",
            "tipo": "booleano",
            "uso": "Disponible en facturación",
        },
        {"nombre": "costo_ultimo", "tipo": "decimal", "uso": "Último costo registrado"},
        {"nombre": "es_kit", "tipo": "booleano", "uso": "Producto compuesto"},
        {"nombre": "peso_kg", "tipo": "decimal", "uso": "Peso para logística"},
    ],
}

TABLAS_RELACIONADAS = [
    {
        "tabla": "inp_unidad_de_medida",
        "relacion": "producto.unidad_medida",
        "descripcion": "Unidad de venta o compra (und, kg, caja…).",
        "campos_utiles": ["descripcion", "codigo_dian"],
    },
    {
        "tabla": "inp_grupo",
        "relacion": "producto.grupo",
        "descripcion": "Clasificación principal del catálogo.",
        "campos_utiles": ["descripcion", "codigo"],
    },
    {
        "tabla": "inp_subgrupo",
        "relacion": "producto.subgrupo",
        "descripcion": "Subclasificación dentro del grupo.",
        "campos_utiles": ["descripcion", "codigo"],
    },
    {
        "tabla": "inp_tipo_de_inventario",
        "relacion": "producto.tipo_inventario",
        "descripcion": "Tipo contable o de inventario.",
        "campos_utiles": ["descripcion"],
    },
    {
        "tabla": "inp_producto_precio",
        "relacion": "producto.producto_precio",
        "descripcion": "Lista de precios (1, 2, 3…).",
        "campos_utiles": ["numero_precio", "precio", "activo"],
    },
    {
        "tabla": "inp_producto_codigo_barra",
        "relacion": "producto.producto_codigo_barra",
        "descripcion": "Códigos de barras alternativos.",
        "campos_utiles": ["codigo_barra"],
    },
    {
        "tabla": "dian_tarifa_iva",
        "relacion": "producto.tarifa_iva",
        "descripcion": "Tarifa de IVA DIAN.",
        "campos_utiles": ["descripcion", "porcentaje"],
    },
    {
        "tabla": "dian_tarifa_inc",
        "relacion": "producto.tarifa_inc",
        "descripcion": "Impuesto nacional al consumo.",
        "campos_utiles": ["descripcion", "porcentaje"],
    },
    {
        "tabla": "inp_producto_etiqueta",
        "relacion": "producto.etiquetas (M2M)",
        "descripcion": "Etiquetas comerciales o de ecommerce.",
        "campos_utiles": ["descripcion"],
    },
    {
        "tabla": "inp_documento_item",
        "relacion": "producto → líneas de factura",
        "descripcion": "Historial de ventas/compras por producto.",
        "campos_utiles": ["cantidad", "precio_total", "costo_total", "documento_id"],
    },
]

CONSULTAS_AVANZADAS_SUGERIDAS = [
    "Contar productos activos por grupo o subgrupo.",
    "Comparar precios entre listas de precios.",
    "Identificar productos sin movimiento en un periodo (vía analizar_documentos).",
    "Ranking de productos más vendidos por valor o cantidad.",
    "Productos con existencias vs. servicios sin inventario.",
]

ESQUEMA_COMPLETO = {
    "producto": ESQUEMA_PRODUCTO_PRINCIPAL,
    "tablas_relacionadas": TABLAS_RELACIONADAS,
    "consultas_avanzadas": CONSULTAS_AVANZADAS_SUGERIDAS,
    "tools_recomendados": [
        "buscar_productos",
        "analizar_productos",
        "analizar_documentos",
    ],
}
