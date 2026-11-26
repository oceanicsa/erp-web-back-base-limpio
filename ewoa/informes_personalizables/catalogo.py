"""Catálogo allowlist de tablas, campos y filtros para informes personalizables."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

TABLA_TERCEROS = "terceros"
TABLA_PRODUCTOS = "productos"
TABLA_FORMAS_PAGO = "formas_pago"
TABLA_FACTURAS_VENTA = "facturas_venta"
TABLA_FACTURAS_COMPRA = "facturas_compra"

TABLAS_BASE = (
    TABLA_TERCEROS,
    TABLA_PRODUCTOS,
    TABLA_FORMAS_PAGO,
    TABLA_FACTURAS_VENTA,
    TABLA_FACTURAS_COMPRA,
)

BLOQUES_PDF_PERMITIDOS = (
    "encabezado",
    "titulo",
    "filtros_aplicados",
    "resumen_registros",
    "tabla_datos",
    "totales",
    "fecha_generacion",
    "pie",
)

ESTILOS_PDF_DEFAULT = {
    "headerBg": "#f1f5f9",
    "headerText": "#1e3a5f",
    "blockBg": "#ffffff",
    "accent": "#3854c1",
    "text": "#1e3a5f",
    "border": "#e2e8f0",
    "tableHeaderBg": "#f1f5f9",
    "tableHeaderText": "#1e3a5f",
    "tituloBg": "#e8ecf0",
    "tituloText": "#1e3a5f",
    "fontFamily": "Arial, Helvetica, sans-serif",
}

FUENTES_PDF_PERMITIDAS = frozenset(
    {
        "Arial, Helvetica, sans-serif",
        'Georgia, "Times New Roman", serif',
        '"Times New Roman", Times, serif',
        "Verdana, Geneva, sans-serif",
        "Tahoma, Geneva, sans-serif",
    }
)

OPCIONES_PDF_DEFAULT = {
    "filasAlternadas": True,
    "densidadCompacta": False,
    "tamanoFuente": "normal",
    "mostrarNumeracionPaginas": True,
    "bordesTablaCompletos": False,
}

POSICIONES_ENCABEZADO_DEFAULT = {
    "logo": {"x": 2, "y": 8},
    "titulo": {"x": 35, "y": 12},
    "empresa": {"x": 72, "y": 8},
}

POSICIONES_PDF_DEFAULT = {
    "encabezado": dict(POSICIONES_ENCABEZADO_DEFAULT),
}

ELEMENTOS_ENCABEZADO_PERMITIDOS = frozenset(POSICIONES_ENCABEZADO_DEFAULT.keys())

TAMANOS_FUENTE_PDF = frozenset({"pequeno", "normal", "grande"})

BLOQUES_PDF_DEFAULT = [
    "encabezado",
    "filtros_aplicados",
    "tabla_datos",
]

TEXTO_LIBRE_PREFIX = "texto_libre:"


def layout_pdf_default() -> Dict[str, Any]:
    return {
        "bloques": list(BLOQUES_PDF_DEFAULT),
        "estilos": dict(ESTILOS_PDF_DEFAULT),
        "opciones": dict(OPCIONES_PDF_DEFAULT),
        "posiciones": deepcopy(POSICIONES_PDF_DEFAULT),
        "textos_libres": [],
        "orden_columnas": [],
    }


def deduplicar_bloques_pdf_estandar(bloques: List[str]) -> List[str]:
    """Quita el bloque titulo si ya existe encabezado (estructura estándar ERP)."""
    if "encabezado" not in bloques:
        return bloques
    return [bloque for bloque in bloques if bloque != "titulo"]


def es_bloque_texto_libre(clave: str) -> bool:
    return isinstance(clave, str) and clave.startswith(TEXTO_LIBRE_PREFIX)


def id_desde_bloque_texto_libre(clave: str) -> Optional[str]:
    if not es_bloque_texto_libre(clave):
        return None
    identificador = clave[len(TEXTO_LIBRE_PREFIX) :].strip()
    return identificador or None


def _campo(
    key: str, label: str, tipo: str, orm: str, numeric: bool = False
) -> Dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "tipo": tipo,
        "orm": orm,
        "numeric": numeric,
    }


def _filtro(
    key: str,
    label: str,
    componente: str,
    required: bool = False,
    descripcion: str = "",
    tipo: str = "lista",
) -> Dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "componente": componente,
        "required": required,
        "descripcion": descripcion,
        "tipo": tipo,
    }


CATALOGO: Dict[str, Dict[str, Any]] = {
    TABLA_TERCEROS: {
        "key": TABLA_TERCEROS,
        "label": "Terceros",
        "icon": "mdi-account-group-outline",
        "color": "#1565C0",
        "bgColor": "#E3F2FD",
        "descripcion": "Clientes, proveedores y contactos registrados en el sistema.",
        "campos": [
            _campo("identificacion", "Identificación", "texto", "identificacion"),
            _campo("nombre", "Nombre", "texto", "descripcion"),
            _campo(
                "tipo_identificacion",
                "Tipo de identificación",
                "lista",
                "tipo_identificacion__descripcion",
            ),
            _campo(
                "tipo_tercero", "Tipo de tercero", "lista", "tipo_tercero__descripcion"
            ),
            _campo("ciudad", "Ciudad", "lista", "ciudad__descripcion"),
            _campo("direccion", "Dirección", "texto", "direccion"),
            _campo("es_cliente", "Es cliente", "booleano", "es_cliente"),
            _campo("es_proveedor", "Es proveedor", "booleano", "es_proveedor"),
            _campo("vendedor", "Vendedor", "lista", "vendedor__nombre"),
            _campo("activo", "Activo", "booleano", "activo"),
        ],
        "filtros": [
            _filtro(
                "ciudad_id",
                "Ciudad",
                "ciudad",
                descripcion="Filtra terceros por ciudad de residencia o ubicación.",
            ),
            _filtro(
                "tipo_tercero_id",
                "Tipo de tercero",
                "tipo_tercero",
                descripcion="Clasificación comercial o contable del tercero.",
            ),
            _filtro(
                "es_cliente",
                "Solo clientes",
                "es_cliente",
                descripcion="Muestra únicamente terceros marcados como clientes.",
                tipo="booleano",
            ),
            _filtro(
                "es_proveedor",
                "Solo proveedores",
                "es_proveedor",
                descripcion="Muestra únicamente terceros marcados como proveedores.",
                tipo="booleano",
            ),
            _filtro(
                "vendedor_ids",
                "Vendedor",
                "vendedores",
                descripcion="Filtra por uno o varios vendedores asignados.",
            ),
        ],
    },
    TABLA_PRODUCTOS: {
        "key": TABLA_PRODUCTOS,
        "label": "Productos",
        "icon": "mdi-tag-outline",
        "color": "#6A1B9A",
        "bgColor": "#F3E5F5",
        "descripcion": "Catálogo de productos y servicios, inventario y precios.",
        "campos": [
            _campo("codigo", "Código", "texto", "codigo"),
            _campo("descripcion", "Descripción", "texto", "descripcion"),
            _campo("referencia", "Referencia", "texto", "referencia"),
            _campo("grupo", "Grupo", "lista", "grupo__descripcion"),
            _campo("subgrupo", "Subgrupo", "lista", "subgrupo__descripcion"),
            _campo(
                "unidad_medida",
                "Unidad de medida",
                "lista",
                "unidad_medida__descripcion",
            ),
            _campo(
                "tipo_inventario",
                "Tipo de inventario",
                "lista",
                "tipo_inventario__descripcion",
            ),
            _campo("tarifa_iva", "Tarifa IVA", "lista", "tarifa_iva__descripcion"),
            _campo(
                "costo_ultimo", "Costo último", "numero", "costo_ultimo", numeric=True
            ),
            _campo("activo", "Activo", "booleano", "activo"),
        ],
        "filtros": [
            _filtro(
                "grupo_ids",
                "Grupos",
                "grupos",
                descripcion="Limita el informe a productos de uno o varios grupos.",
            ),
            _filtro(
                "producto_id",
                "Producto",
                "producto",
                descripcion="Consulta un producto específico del catálogo.",
            ),
            _filtro(
                "tipo_inventario_ids",
                "Tipo de inventario",
                "tipos_inventario",
                descripcion="Filtra por tipo de manejo de inventario.",
            ),
        ],
    },
    TABLA_FORMAS_PAGO: {
        "key": TABLA_FORMAS_PAGO,
        "label": "Formas de pago",
        "icon": "mdi-credit-card-outline",
        "color": "#00838F",
        "bgColor": "#E0F7FA",
        "descripcion": "Medios de pago configurados y su uso en transacciones.",
        "campos": [
            _campo("descripcion", "Descripción", "texto", "descripcion"),
            _campo("para_compras", "Para compras", "booleano", "para_compras"),
            _campo("para_ventas", "Para ventas", "booleano", "para_ventas"),
            _campo("es_efectivo", "Es efectivo", "booleano", "es_efectivo"),
            _campo(
                "metodo_pago_dian", "Método de pago DIAN", "lista", "metodo_pago_dian"
            ),
            _campo("activo", "Activo", "booleano", "activo"),
        ],
        "filtros": [
            _filtro(
                "para_compras",
                "Para compras",
                "para_compras",
                descripcion="Incluye formas de pago habilitadas en compras.",
                tipo="booleano",
            ),
            _filtro(
                "para_ventas",
                "Para ventas",
                "para_ventas",
                descripcion="Incluye formas de pago habilitadas en ventas.",
                tipo="booleano",
            ),
        ],
    },
    TABLA_FACTURAS_VENTA: {
        "key": TABLA_FACTURAS_VENTA,
        "label": "Facturas de venta",
        "icon": "mdi-cart-outline",
        "color": "#E65100",
        "bgColor": "#FFF3E0",
        "descripcion": "Documentos de venta emitidos, sus líneas y estados.",
        "campos": [
            _campo("prefijo", "Prefijo", "texto", "prefijo"),
            _campo("numero", "Número de factura", "numero", "numero_documento"),
            _campo("fecha", "Fecha de emisión", "fecha", "fecha"),
            _campo("tercero", "Cliente", "lista", "tercero__descripcion"),
            _campo("vendedor", "Vendedor", "lista", "vendedor__nombre"),
            _campo("valor", "Valor total", "numero", "tot_gran_total", numeric=True),
            _campo("estado", "Estado", "lista", "_estado_cartera"),
            _campo(
                "fecha_vencimiento",
                "Fecha de vencimiento",
                "fecha",
                "_fecha_vencimiento",
            ),
            _campo(
                "forma_pago", "Forma de pago", "lista", "forma_de_pago__descripcion"
            ),
            _campo(
                "tipo_documento",
                "Tipo de documento",
                "lista",
                "tipo_de_documento__descripcion",
            ),
        ],
        "filtros": [
            _filtro(
                "fecha_desde",
                "Rango de fechas",
                "rango_fechas",
                required=True,
                descripcion="Periodo de emisión del documento. Obligatorio en facturas.",
                tipo="fecha",
            ),
            _filtro(
                "tercero_id",
                "Cliente",
                "tercero",
                descripcion="Filtra por un cliente específico.",
            ),
            _filtro(
                "vendedor_ids",
                "Vendedor",
                "vendedores",
                descripcion="Filtra por vendedor asignado al documento.",
            ),
            _filtro(
                "tipo_documento_ids",
                "Tipo de documento",
                "tipos_documento",
                descripcion="Selecciona uno o varios tipos de factura o nota.",
            ),
            _filtro(
                "bodega_ids",
                "Bodega",
                "bodegas",
                descripcion="Filtra movimientos asociados a bodegas concretas.",
            ),
            _filtro(
                "forma_pago_ids",
                "Forma de pago",
                "formas_pago",
                descripcion="Filtra por medio de pago registrado en el documento.",
            ),
            _filtro(
                "producto_id",
                "Producto",
                "producto",
                descripcion="Incluye solo documentos que contengan ese producto.",
            ),
            _filtro(
                "grupo_ids",
                "Grupos",
                "grupos",
                descripcion="Filtra documentos con productos de ciertos grupos.",
            ),
            _filtro(
                "estados",
                "Estado de cartera",
                "estados_cartera",
                descripcion="Pendiente, vencida o pagada según saldo en cartera.",
            ),
        ],
    },
    TABLA_FACTURAS_COMPRA: {
        "key": TABLA_FACTURAS_COMPRA,
        "label": "Facturas de compra",
        "icon": "mdi-briefcase-outline",
        "color": "#2E7D32",
        "bgColor": "#E8F5E9",
        "descripcion": "Documentos de compra registrados a proveedores.",
        "campos": [
            _campo("prefijo", "Prefijo", "texto", "prefijo"),
            _campo("numero", "Número de factura", "numero", "numero_documento"),
            _campo("fecha", "Fecha de emisión", "fecha", "fecha"),
            _campo("tercero", "Proveedor", "lista", "tercero__descripcion"),
            _campo("valor", "Valor total", "numero", "tot_gran_total", numeric=True),
            _campo("estado", "Estado", "lista", "_estado_cartera"),
            _campo(
                "fecha_vencimiento",
                "Fecha de vencimiento",
                "fecha",
                "_fecha_vencimiento",
            ),
            _campo(
                "forma_pago", "Forma de pago", "lista", "forma_de_pago__descripcion"
            ),
            _campo(
                "tipo_documento",
                "Tipo de documento",
                "lista",
                "tipo_de_documento__descripcion",
            ),
        ],
        "filtros": [
            _filtro(
                "fecha_desde",
                "Rango de fechas",
                "rango_fechas",
                required=True,
                descripcion="Periodo de emisión del documento. Obligatorio en facturas.",
                tipo="fecha",
            ),
            _filtro(
                "tercero_id",
                "Proveedor",
                "tercero",
                descripcion="Filtra por un proveedor específico.",
            ),
            _filtro(
                "tipo_documento_ids",
                "Tipo de documento",
                "tipos_documento",
                descripcion="Selecciona uno o varios tipos de documento de compra.",
            ),
            _filtro(
                "bodega_ids",
                "Bodega",
                "bodegas",
                descripcion="Filtra movimientos asociados a bodegas concretas.",
            ),
            _filtro(
                "forma_pago_ids",
                "Forma de pago",
                "formas_pago",
                descripcion="Filtra por medio de pago registrado en el documento.",
            ),
            _filtro(
                "producto_id",
                "Producto",
                "producto",
                descripcion="Incluye solo documentos que contengan ese producto.",
            ),
            _filtro(
                "grupo_ids",
                "Grupos",
                "grupos",
                descripcion="Filtra documentos con productos de ciertos grupos.",
            ),
            _filtro(
                "estados",
                "Estado de cartera",
                "estados_cartera",
                descripcion="Pendiente, vencida o pagada según saldo en cartera.",
            ),
        ],
    },
}


def listar_tablas() -> List[Dict[str, Any]]:
    return [deepcopy(_public_tabla(tabla)) for tabla in TABLAS_BASE]


def obtener_tabla(tabla_base: str) -> Dict[str, Any]:
    if tabla_base not in CATALOGO:
        raise KeyError(tabla_base)
    return deepcopy(_public_tabla(tabla_base))


def _public_tabla(tabla_base: str) -> Dict[str, Any]:
    tabla = CATALOGO[tabla_base]
    return {
        "key": tabla["key"],
        "label": tabla["label"],
        "icon": tabla["icon"],
        "color": tabla["color"],
        "bgColor": tabla["bgColor"],
        "descripcion": tabla["descripcion"],
        "campos": [
            {
                "key": campo["key"],
                "label": campo["label"],
                "tipo": campo["tipo"],
                "numeric": campo["numeric"],
            }
            for campo in tabla["campos"]
        ],
        "filtros": [
            {
                "key": filtro["key"],
                "label": filtro["label"],
                "componente": filtro["componente"],
                "required": filtro["required"],
                "descripcion": filtro.get("descripcion", ""),
                "tipo": filtro.get("tipo", "lista"),
            }
            for filtro in tabla["filtros"]
        ],
    }


def mapa_campos(tabla_base: str) -> Dict[str, Dict[str, Any]]:
    return {campo["key"]: deepcopy(campo) for campo in CATALOGO[tabla_base]["campos"]}


def mapa_filtros(tabla_base: str) -> Dict[str, Dict[str, Any]]:
    mapping = {item["key"]: item for item in CATALOGO[tabla_base]["filtros"]}
    mapping.setdefault(
        "fecha_hasta",
        {"key": "fecha_hasta", "label": "Fecha hasta", "componente": "rango_fechas"},
    )
    mapping.setdefault(
        "periodo_desde_id",
        {"key": "periodo_desde_id", "label": "Periodo desde", "componente": "periodo"},
    )
    mapping.setdefault(
        "periodo_hasta_id",
        {"key": "periodo_hasta_id", "label": "Periodo hasta", "componente": "periodo"},
    )
    return mapping


def keys_campos_validos(tabla_base: str) -> frozenset:
    return frozenset(mapa_campos(tabla_base).keys())


def keys_filtros_validos(tabla_base: str) -> frozenset:
    return frozenset(item["key"] for item in CATALOGO[tabla_base]["filtros"]) | {
        "fecha_hasta",
        "periodo_desde_id",
        "periodo_hasta_id",
    }


def keys_filtros_catalogo(tabla_base: str) -> frozenset:
    return frozenset(item["key"] for item in CATALOGO[tabla_base]["filtros"])


def filtros_requeridos(tabla_base: str) -> List[str]:
    return [
        item["key"] for item in CATALOGO[tabla_base]["filtros"] if item.get("required")
    ]


def validar_filtros_habilitados(tabla_base: str, filtros) -> List[str]:
    if filtros is None:
        filtros = []
    if not isinstance(filtros, list):
        raise TypeError("filtros_habilitados debe ser una lista")
    permitidos = keys_filtros_catalogo(tabla_base)
    limpios: List[str] = []
    for key in filtros:
        if not isinstance(key, str) or key not in permitidos:
            continue
        if key not in limpios:
            limpios.append(key)
    for key in filtros_requeridos(tabla_base):
        if key not in limpios:
            limpios.insert(0, key)
    return limpios


def filtros_habilitados_efectivos(estructura) -> List[str]:
    habilitados = getattr(estructura, "filtros_habilitados", None)
    if habilitados is None:
        return [item["key"] for item in CATALOGO[estructura.tabla_base]["filtros"]]
    if habilitados:
        return list(habilitados)
    return filtros_requeridos(estructura.tabla_base)


def campo_por_key(tabla_base: str, key: str) -> Optional[Dict[str, Any]]:
    return mapa_campos(tabla_base).get(key)


def tabla_label(tabla_base: str) -> str:
    return CATALOGO[tabla_base]["label"]
