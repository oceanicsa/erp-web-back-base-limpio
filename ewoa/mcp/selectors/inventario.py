"""Consultas de existencias (SaldoProducto) de solo lectura."""

from __future__ import annotations

from typing import Any

from django.db import router
from django.db.models import Max, QuerySet, Sum

from ewoa.inventory.models.documentos import SaldoProducto
from ewoa.mcp.utils.db_schema import campos_disponibles, filtrar_only

_CANDIDATOS_SALDO = (
    "id",
    "anio",
    "mes",
    "saldo_total",
    "costo_total",
    "ultimo_costo",
    "producto_id",
    "producto__codigo",
    "producto__descripcion",
    "bodega_id",
    "bodega__descripcion",
)


def _campos_saldo_only(db_alias: str) -> tuple[str, ...]:
    return filtrar_only(SaldoProducto, db_alias, _CANDIDATOS_SALDO)


def _ultimo_periodo(db_alias: str) -> tuple[int, int] | None:
    cols = campos_disponibles(db_alias, SaldoProducto._meta.db_table, ("anio", "mes"))
    if "anio" not in cols or "mes" not in cols:
        return None

    agregado = SaldoProducto.objects.using(db_alias).aggregate(
        max_anio=Max("anio"),
        max_mes=Max("mes"),
    )
    anio = agregado.get("max_anio")
    if anio is None:
        return None

    mes = (
        SaldoProducto.objects.using(db_alias)
        .filter(anio=anio)
        .aggregate(max_mes=Max("mes"))["max_mes"]
    )
    if mes is None:
        return None
    return int(anio), int(mes)


def consultar_existencias(
    *,
    producto_id: int | None = None,
    bodega_id: int | None = None,
    solo_con_stock: bool = False,
) -> tuple[QuerySet[SaldoProducto], tuple[int, int] | None]:
    db_alias = router.db_for_read(SaldoProducto)
    periodo = _ultimo_periodo(db_alias)
    if periodo is None:
        return SaldoProducto.objects.none(), None

    anio, mes = periodo
    consulta = (
        SaldoProducto.objects.using(db_alias)
        .select_related("producto", "bodega")
        .only(*_campos_saldo_only(db_alias))
        .filter(anio=anio, mes=mes)
        .order_by("producto__descripcion", "bodega__descripcion")
    )

    if producto_id is not None:
        consulta = consulta.filter(producto_id=producto_id)
    if bodega_id is not None:
        consulta = consulta.filter(bodega_id=bodega_id)
    if solo_con_stock:
        consulta = consulta.filter(saldo_total__gt=0)

    return consulta, periodo


def existencias_producto(
    producto_id: int,
    *,
    incluir_costo: bool = False,
) -> list[dict[str, Any]]:
    consulta, periodo = consultar_existencias(producto_id=producto_id)
    return [
        serializar_saldo(saldo, periodo=periodo, incluir_costo=incluir_costo)
        for saldo in consulta
    ]


def serializar_saldo(
    saldo: SaldoProducto,
    *,
    periodo: tuple[int, int] | None = None,
    incluir_costo: bool = False,
) -> dict[str, Any]:
    fila: dict[str, Any] = {
        "producto_id": saldo.producto_id,
        "producto_codigo": saldo.producto.codigo,
        "producto": saldo.producto.descripcion,
        "bodega_id": saldo.bodega_id,
        "bodega": saldo.bodega.descripcion,
        "saldo": float(saldo.saldo_total),
    }

    db_alias = router.db_for_read(SaldoProducto)
    cols = campos_disponibles(
        db_alias,
        SaldoProducto._meta.db_table,
        ("costo_total", "ultimo_costo", "anio", "mes"),
    )
    if incluir_costo:
        if "costo_total" in cols:
            fila["costo_total"] = float(saldo.costo_total)
        if "ultimo_costo" in cols:
            fila["ultimo_costo"] = float(saldo.ultimo_costo)
    if periodo:
        fila["periodo"] = f"{periodo[0]}-{periodo[1]:02d}"
    elif "anio" in cols and "mes" in cols:
        fila["periodo"] = f"{saldo.anio}-{saldo.mes:02d}"

    return fila


def totales_existencias(consulta: QuerySet[SaldoProducto]) -> dict[str, Any]:
    agregado = consulta.aggregate(saldo_total=Sum("saldo_total"))
    return {
        "filas": consulta.count(),
        "saldo_total": float(agregado["saldo_total"] or 0),
    }
