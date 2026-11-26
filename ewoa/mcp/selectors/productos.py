"""Consultas de solo lectura sobre el catálogo de productos."""

from __future__ import annotations

from typing import Any

from django.db import router
from django.db.models import Count, Q, QuerySet

from ewoa.inventory.models.productos import (
    Producto,
    ProductoCodigoBarra,
    ProductoPrecio,
)
from ewoa.mcp.utils.db_schema import campos_disponibles, filtrar_only

_CANDIDATOS_PRODUCTO = (
    "id",
    "codigo",
    "descripcion",
    "referencia",
    "detalles",
    "maneja_existencias",
    "usar_en_facturacion",
    "activo",
    "es_kit",
    "costo_ultimo",
    "unidad_medida_id",
    "unidad_medida__descripcion",
    "grupo_id",
    "grupo__descripcion",
    "subgrupo_id",
    "subgrupo__descripcion",
    "tipo_inventario_id",
    "tipo_inventario__descripcion",
    "tarifa_iva_id",
    "tarifa_iva__descripcion",
    "tarifa_iva__porcentaje",
    "tarifa_inc_id",
    "tarifa_inc__descripcion",
)
_CANDIDATOS_PRECIO = ("id", "producto_id", "precio", "activo", "numero_precio")
_CANDIDATOS_BARRA = ("id", "producto_id", "codigo_barra")


def _campos_producto_only(db_alias: str) -> tuple[str, ...]:
    return filtrar_only(Producto, db_alias, _CANDIDATOS_PRODUCTO)


def _consulta_base(db_alias: str | None = None) -> QuerySet[Producto]:
    alias = db_alias or router.db_for_read(Producto)
    return Producto.objects.select_related(
        "unidad_medida",
        "grupo",
        "subgrupo",
        "tipo_inventario",
        "tarifa_iva",
        "tarifa_inc",
    ).only(*_campos_producto_only(alias))


def buscar(
    texto: str = "",
    *,
    solo_activos: bool = True,
    grupo_id: int | None = None,
    subgrupo_id: int | None = None,
    tipo_inventario_id: int | None = None,
    es_kit: bool | None = None,
    maneja_existencias: bool | None = None,
) -> QuerySet[Producto]:
    consulta = _consulta_base()

    if solo_activos:
        consulta = consulta.filter(activo=True)

    if grupo_id is not None:
        consulta = consulta.filter(grupo_id=grupo_id)
    if subgrupo_id is not None:
        consulta = consulta.filter(subgrupo_id=subgrupo_id)
    if tipo_inventario_id is not None:
        consulta = consulta.filter(tipo_inventario_id=tipo_inventario_id)
    if es_kit is not None:
        consulta = consulta.filter(es_kit=es_kit)
    if maneja_existencias is not None:
        consulta = consulta.filter(maneja_existencias=maneja_existencias)

    if texto:
        filtros_texto = campos_disponibles(
            consulta.db,
            Producto._meta.db_table,
            ("descripcion", "codigo", "referencia", "detalles"),
        )
        condicion = Q()
        for campo in filtros_texto:
            condicion |= Q(**{f"{campo}__icontains": texto})
        if condicion:
            consulta = consulta.filter(condicion)

    return consulta.order_by("descripcion")


def obtener_por_id(producto_id: int) -> Producto | None:
    return _consulta_base().filter(pk=producto_id).first()


def listar_activos() -> QuerySet[Producto]:
    return _consulta_base().filter(activo=True).order_by("descripcion")


def precios_producto(
    producto_id: int, db_alias: str | None = None
) -> list[dict[str, Any]]:
    alias = db_alias or router.db_for_read(ProductoPrecio)
    campos = filtrar_only(ProductoPrecio, alias, _CANDIDATOS_PRECIO)
    if "precio" not in campos:
        return []

    filas = (
        ProductoPrecio.objects.using(alias)
        .only(*campos)
        .filter(producto_id=producto_id, activo=True)
        .order_by("numero_precio")
    )
    return [
        {
            "lista": precio.numero_precio,
            "precio": float(precio.precio),
        }
        for precio in filas
    ]


def codigos_barra_producto(producto_id: int, db_alias: str | None = None) -> list[str]:
    alias = db_alias or router.db_for_read(ProductoCodigoBarra)
    campos = filtrar_only(ProductoCodigoBarra, alias, _CANDIDATOS_BARRA)
    if "codigo_barra" not in campos:
        return []

    return list(
        ProductoCodigoBarra.objects.using(alias)
        .only(*campos)
        .filter(producto_id=producto_id)
        .values_list("codigo_barra", flat=True)
    )


def primer_precio_venta(producto_id: int, db_alias: str | None = None) -> float | None:
    precios = precios_producto(producto_id, db_alias)
    return precios[0]["precio"] if precios else None


def serializar_producto(
    producto: Producto,
    *,
    db_alias: str | None = None,
    incluir_precio: bool = False,
    incluir_detalle: bool = False,
    incluir_costo: bool = False,
) -> dict[str, Any]:
    alias = db_alias or router.db_for_read(Producto)
    fila: dict[str, Any] = {
        "id": producto.id,
        "codigo": producto.codigo,
        "descripcion": producto.descripcion,
        "referencia": producto.referencia or "",
        "unidad_medida": (
            producto.unidad_medida.descripcion if producto.unidad_medida else ""
        ),
        "maneja_existencias": producto.maneja_existencias,
    }

    cols = campos_disponibles(
        alias,
        Producto._meta.db_table,
        ("activo", "detalles", "es_kit", "costo_ultimo", "usar_en_facturacion"),
    )
    if "activo" in cols:
        fila["activo"] = producto.activo
    if "detalles" in cols and producto.detalles:
        fila["detalles"] = producto.detalles
    if "es_kit" in cols:
        fila["es_kit"] = producto.es_kit
    if incluir_costo and "costo_ultimo" in cols and producto.costo_ultimo:
        fila["costo_ultimo"] = float(producto.costo_ultimo)

    if incluir_detalle or incluir_precio:
        if producto.grupo:
            fila["grupo"] = producto.grupo.descripcion
        if producto.subgrupo:
            fila["subgrupo"] = producto.subgrupo.descripcion
        if producto.tipo_inventario:
            fila["tipo_inventario"] = producto.tipo_inventario.descripcion
        if producto.tarifa_iva:
            fila["tarifa_iva"] = producto.tarifa_iva.descripcion
            if hasattr(producto.tarifa_iva, "porcentaje"):
                fila["iva_porcentaje"] = float(producto.tarifa_iva.porcentaje)
        if producto.tarifa_inc:
            fila["tarifa_inc"] = producto.tarifa_inc.descripcion

    if incluir_precio:
        precios = precios_producto(producto.id, alias)
        fila["precio"] = precios[0]["precio"] if precios else None
        fila["precios"] = precios
        fila["codigos_barra"] = codigos_barra_producto(producto.id, alias)

    return fila


def agrupar_catalogo(
    *,
    agrupar_por: str,
    solo_activos: bool = True,
) -> list[dict[str, Any]]:
    consulta = _consulta_base()
    if solo_activos:
        consulta = consulta.filter(activo=True)

    alias = consulta.db
    opciones = {
        "grupo": ("grupo_id", "grupo__descripcion"),
        "subgrupo": ("subgrupo_id", "subgrupo__descripcion"),
        "tipo_inventario": ("tipo_inventario_id", "tipo_inventario__descripcion"),
        "activo": ("activo",),
        "tarifa_iva": ("tarifa_iva_id", "tarifa_iva__descripcion"),
        "es_kit": ("es_kit",),
    }
    campos = opciones.get(agrupar_por)
    if campos is None:
        raise ValueError(f"agrupar_por debe ser uno de: {', '.join(sorted(opciones))}.")

    filas = list(
        consulta.values(*campos).annotate(cantidad=Count("id")).order_by("-cantidad")
    )

    resultado: list[dict[str, Any]] = []
    for fila in filas:
        etiqueta = ""
        if agrupar_por == "activo":
            etiqueta = "Activos" if fila.get("activo") else "Inactivos"
        elif agrupar_por == "es_kit":
            etiqueta = "Kits" if fila.get("es_kit") else "No kits"
        elif len(campos) == 2:
            etiqueta = fila.get(campos[1]) or "(Sin clasificar)"
        else:
            etiqueta = str(fila.get(campos[0], "(Sin clasificar)"))

        resultado.append(
            {
                "etiqueta": etiqueta,
                "cantidad": fila["cantidad"],
                "agrupacion": agrupar_por,
            }
        )

    return resultado
