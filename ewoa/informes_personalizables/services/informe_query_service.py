"""Consulta allowlist de informes personalizables vía ORM."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from django.db.models import Case, CharField, F, QuerySet, Sum, Value, When
from django.utils import timezone

from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import Tercero
from ewoa.informes_personalizables.catalogo import (
    TABLA_FACTURAS_COMPRA,
    TABLA_FACTURAS_VENTA,
    TABLA_FORMAS_PAGO,
    TABLA_PRODUCTOS,
    TABLA_TERCEROS,
    campo_por_key,
    filtros_habilitados_efectivos,
    filtros_requeridos,
    keys_campos_validos,
    keys_filtros_validos,
    mapa_filtros,
)
from ewoa.informes_personalizables.errors import (
    InformePersonalizableDatosInvalidosError,
)
from ewoa.informes_personalizables.models import EstructuraInforme
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices
from ewoa.inventory.models.forma_pago import FormaDePago, ValoresMetodoDePagoDian
from ewoa.inventory.models.productos import Producto

PAGE_SIZE_DEFAULT = 50
PAGE_SIZE_MAX = 200
EXPORT_ROW_CAP = 10_000

METODO_PAGO_LABEL = {
    ValoresMetodoDePagoDian.SIN_DEFINIR: "Sin definir",
    ValoresMetodoDePagoDian.CONTADO: "Contado",
    ValoresMetodoDePagoDian.CREDITO: "Crédito",
}

ESTADO_LABEL = {
    "pagada": "Pagada",
    "vencida": "Vencida",
    "pendiente": "Pendiente",
}


def _as_int_list(valor) -> List[int]:
    if valor is None or valor == "":
        return []
    if isinstance(valor, list):
        resultado = []
        for item in valor:
            try:
                resultado.append(int(item))
            except (TypeError, ValueError):
                continue
        return resultado
    try:
        return [int(valor)]
    except (TypeError, ValueError):
        return []


def _as_optional_int(valor) -> Optional[int]:
    if valor is None or valor == "":
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _as_optional_bool(valor) -> Optional[bool]:
    if valor is None or valor == "":
        return None
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str):
        lowered = valor.lower()
        if lowered in {"true", "1", "si", "sí"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return None


def _as_date(valor) -> Optional[date]:
    if isinstance(valor, (list, tuple)):
        valor = valor[0] if valor else None
    if not valor:
        return None
    if isinstance(valor, date) and not isinstance(valor, datetime):
        return valor
    if isinstance(valor, datetime):
        return valor.date()
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def _formato_valor(valor: Any, tipo: str) -> Any:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return format(valor.quantize(Decimal("0.01")), "f")
    if tipo == "lista" and isinstance(valor, int) and valor in METODO_PAGO_LABEL:
        return METODO_PAGO_LABEL[valor]
    if isinstance(valor, str) and valor in ESTADO_LABEL:
        return ESTADO_LABEL[valor]
    return valor


def _columnas(estructura: EstructuraInforme) -> List[Dict[str, Any]]:
    validos = keys_campos_validos(estructura.tabla_base)
    columnas = []
    for item in sorted(estructura.campos or [], key=lambda c: c.get("orden", 0)):
        key = item.get("key")
        if key not in validos:
            raise InformePersonalizableDatosInvalidosError(
                f"El campo '{key}' no es válido para esta tabla.",
                campo="campos",
            )
        meta = campo_por_key(estructura.tabla_base, key)
        columnas.append(meta)
    if not columnas:
        raise InformePersonalizableDatosInvalidosError(
            "La estructura no tiene campos válidos.",
            campo="campos",
        )
    return columnas


def _claves_filtro_runtime(tabla_base: str, habilitados: list) -> set:
    claves: set = set()
    mapping = mapa_filtros(tabla_base)
    for key in habilitados:
        item = mapping.get(key, {})
        componente = item.get("componente", "")
        if componente == "rango_fechas":
            claves.update({"fecha_desde", "fecha_hasta"})
        else:
            claves.add(key)
    return claves


def _merge_filtros(estructura: EstructuraInforme, override: Optional[dict]) -> dict:
    merged = dict(estructura.filtros_default or {})
    if override:
        merged.update({k: v for k, v in override.items() if v is not None})
    habilitados = _claves_filtro_runtime(
        estructura.tabla_base,
        filtros_habilitados_efectivos(estructura),
    )
    permitidos = keys_filtros_validos(estructura.tabla_base)
    return {
        k: v
        for k, v in merged.items()
        if k in permitidos and (not habilitados or k in habilitados)
    }


def _rango_periodo(filtros: dict) -> Tuple[Optional[date], Optional[date]]:
    desde_id = _as_optional_int(filtros.get("periodo_desde_id"))
    hasta_id = _as_optional_int(filtros.get("periodo_hasta_id"))
    fecha_desde = _as_date(filtros.get("fecha_desde"))
    fecha_hasta = _as_date(filtros.get("fecha_hasta"))
    if desde_id:
        periodo = Periodo.objects.filter(pk=desde_id).first()
        if periodo:
            fecha_desde = date(periodo.anio, periodo.mes, 1)
    if hasta_id:
        periodo = Periodo.objects.filter(pk=hasta_id).first()
        if periodo:
            if periodo.mes == 12:
                fecha_hasta = date(periodo.anio, 12, 31)
            else:
                siguiente = date(periodo.anio, periodo.mes + 1, 1)
                fecha_hasta = date.fromordinal(siguiente.toordinal() - 1)
    return fecha_desde, fecha_hasta


def _queryset_terceros(filtros: dict) -> QuerySet:
    qs = Tercero.objects.filter(activo=True)
    ciudad_id = _as_optional_int(filtros.get("ciudad_id"))
    if ciudad_id:
        qs = qs.filter(ciudad_id=ciudad_id)
    tipo_id = _as_optional_int(filtros.get("tipo_tercero_id"))
    if tipo_id:
        qs = qs.filter(tipo_tercero_id=tipo_id)
    es_cliente = _as_optional_bool(filtros.get("es_cliente"))
    if es_cliente is not None:
        qs = qs.filter(es_cliente=es_cliente)
    es_proveedor = _as_optional_bool(filtros.get("es_proveedor"))
    if es_proveedor is not None:
        qs = qs.filter(es_proveedor=es_proveedor)
    vendedores = _as_int_list(filtros.get("vendedor_ids"))
    if vendedores:
        qs = qs.filter(vendedor_id__in=vendedores)
    return qs.order_by("descripcion")


def _queryset_productos(filtros: dict) -> QuerySet:
    qs = Producto.objects.filter(activo=True)
    grupos = _as_int_list(filtros.get("grupo_ids"))
    if grupos:
        qs = qs.filter(grupo_id__in=grupos)
    producto_id = _as_optional_int(filtros.get("producto_id"))
    if producto_id:
        qs = qs.filter(pk=producto_id)
    tipos = _as_int_list(filtros.get("tipo_inventario_ids"))
    if tipos:
        qs = qs.filter(tipo_inventario_id__in=tipos)
    return qs.order_by("codigo")


def _queryset_formas_pago(filtros: dict) -> QuerySet:
    qs = FormaDePago.objects.filter(activo=True)
    para_compras = _as_optional_bool(filtros.get("para_compras"))
    if para_compras is not None:
        qs = qs.filter(para_compras=para_compras)
    para_ventas = _as_optional_bool(filtros.get("para_ventas"))
    if para_ventas is not None:
        qs = qs.filter(para_ventas=para_ventas)
    return qs.order_by("descripcion")


def _annotar_cartera(qs: QuerySet, tabla_base: str) -> QuerySet:
    hoy = timezone.localdate()
    if tabla_base == TABLA_FACTURAS_VENTA:
        related = "cxc_documento"
        fecha_venc = f"{related}__fecha_vencimiento"
        saldo = f"{related}__saldo"
    else:
        related = "cxp_documento"
        fecha_venc = f"{related}__fecha_vencimiento"
        saldo = f"{related}__saldo"
    return qs.annotate(
        _fecha_vencimiento=F(fecha_venc),
        _estado_cartera=Case(
            When(**{f"{saldo}__lte": 0}, then=Value("pagada")),
            When(**{f"{fecha_venc}__lt": hoy}, then=Value("vencida")),
            default=Value("pendiente"),
            output_field=CharField(),
        ),
    )


def _queryset_documentos(tabla_base: str, filtros: dict) -> QuerySet:
    if tabla_base == TABLA_FACTURAS_VENTA:
        clase = TipoDocumentoConstants.CLASE_FACTURA_VENTA
    else:
        clase = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    qs = Documento.objects.filter(
        tipo_de_documento__clase_documento=clase,
        anulado=False,
        activo=True,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    fecha_desde, fecha_hasta = _rango_periodo(filtros)
    if fecha_desde:
        qs = qs.filter(fecha__gte=fecha_desde)
    if fecha_hasta:
        qs = qs.filter(fecha__lte=fecha_hasta)
    tercero_id = _as_optional_int(filtros.get("tercero_id"))
    if tercero_id:
        qs = qs.filter(tercero_id=tercero_id)
    vendedores = _as_int_list(filtros.get("vendedor_ids"))
    if vendedores:
        qs = qs.filter(vendedor_id__in=vendedores)
    tipos = _as_int_list(filtros.get("tipo_documento_ids"))
    if tipos:
        qs = qs.filter(tipo_de_documento_id__in=tipos)
    formas = _as_int_list(filtros.get("forma_pago_ids"))
    if formas:
        qs = qs.filter(forma_de_pago_id__in=formas)
    bodegas = _as_int_list(filtros.get("bodega_ids"))
    if bodegas:
        qs = qs.filter(documentos_items__bodega_id__in=bodegas)
    producto_id = _as_optional_int(filtros.get("producto_id"))
    if producto_id:
        qs = qs.filter(documentos_items__producto_id=producto_id)
    grupos = _as_int_list(filtros.get("grupo_ids"))
    if grupos:
        qs = qs.filter(documentos_items__producto__grupo_id__in=grupos)
    if bodegas or producto_id or grupos:
        qs = qs.distinct()
    qs = _annotar_cartera(qs, tabla_base)
    estados = filtros.get("estados") or []
    if isinstance(estados, str):
        estados = [item.strip() for item in estados.split(",") if item.strip()]
    if estados:
        qs = qs.filter(_estado_cartera__in=estados)
    return qs.order_by("-fecha", "-numero_documento")


def _queryset(tabla_base: str, filtros: dict) -> QuerySet:
    if tabla_base == TABLA_TERCEROS:
        return _queryset_terceros(filtros)
    if tabla_base == TABLA_PRODUCTOS:
        return _queryset_productos(filtros)
    if tabla_base == TABLA_FORMAS_PAGO:
        return _queryset_formas_pago(filtros)
    if tabla_base in {TABLA_FACTURAS_VENTA, TABLA_FACTURAS_COMPRA}:
        return _queryset_documentos(tabla_base, filtros)
    raise InformePersonalizableDatosInvalidosError(
        f"Tabla '{tabla_base}' no soportada.",
        campo="tabla_base",
    )


def _filas_desde_values(
    rows: List[dict], columnas: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    filas = []
    for row in rows:
        fila = {}
        for columna in columnas:
            crudo = row.get(columna["orm"])
            fila[columna["key"]] = _formato_valor(crudo, columna["tipo"])
        filas.append(fila)
    return filas


def _indice_columna_etiqueta_totales(columnas: List[Dict[str, Any]]) -> int:
    for index, columna in enumerate(columnas):
        if not columna.get("numeric"):
            return index
    return 0


def _totales_desde_queryset(
    qs: QuerySet, columnas: List[Dict[str, Any]]
) -> Dict[str, Any]:
    agregados = {
        columna["key"]: Sum(columna["orm"])
        for columna in columnas
        if columna.get("numeric")
    }
    if not agregados:
        return {}
    try:
        fila_agregada = qs.aggregate(**agregados)
    except (TypeError, ValueError):
        return {}
    totales: Dict[str, Any] = {}
    for key, valor in fila_agregada.items():
        if valor is None:
            continue
        try:
            totales[key] = format(Decimal(str(valor)).quantize(Decimal("0.01")), "f")
        except (TypeError, ValueError, ArithmeticError):
            continue
    return totales


def ejecutar(
    estructura: EstructuraInforme,
    filtros_override: Optional[dict] = None,
    page: int = 1,
    page_size: int = PAGE_SIZE_DEFAULT,
    para_export: bool = False,
) -> Dict[str, Any]:
    columnas = _columnas(estructura)
    filtros = _merge_filtros(estructura, filtros_override)
    for key in filtros_requeridos(estructura.tabla_base):
        if key == "fecha_desde" and not _rango_periodo(filtros)[0]:
            raise InformePersonalizableDatosInvalidosError(
                "El rango de fechas es obligatorio para esta tabla.",
                campo="fecha_desde",
            )
    qs = _queryset(estructura.tabla_base, filtros)
    totales = _totales_desde_queryset(qs, columnas)
    orm_paths = [columna["orm"] for columna in columnas]
    qs_values = qs.values(*orm_paths)
    total = qs_values.count()
    if para_export:
        rows = list(qs_values[:EXPORT_ROW_CAP])
        page = 1
        page_size = len(rows)
    else:
        size = min(max(page_size, 1), PAGE_SIZE_MAX)
        page = max(page, 1)
        offset = (page - 1) * size
        rows = list(qs_values[offset : offset + size])
        page_size = size
    filas = _filas_desde_values(rows, columnas)
    return {
        "columnas": [
            {
                "key": c["key"],
                "label": c["label"],
                "tipo": c["tipo"],
                "numeric": c["numeric"],
            }
            for c in columnas
        ],
        "filas": filas,
        "totales": totales,
        "totales_label_index": _indice_columna_etiqueta_totales(columnas),
        "count": total,
        "page": page,
        "page_size": page_size,
        "filtros_aplicados": filtros,
    }
