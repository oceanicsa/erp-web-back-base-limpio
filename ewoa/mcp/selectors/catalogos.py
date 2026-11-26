"""Consultas de catálogos pequeños (formas de pago, vendedores)."""

from __future__ import annotations

from typing import Any

from django.db import router
from django.db.models import QuerySet

from ewoa.common.models.vendedor import Vendedores
from ewoa.inventory.models.forma_pago import FormaDePago, ValoresMetodoDePagoDian
from ewoa.mcp.utils.db_schema import campos_disponibles, filtrar_only

_METODO_PAGO = {
    ValoresMetodoDePagoDian.SIN_DEFINIR: "Sin definir",
    ValoresMetodoDePagoDian.CONTADO: "Contado",
    ValoresMetodoDePagoDian.CREDITO: "Crédito",
}

_CANDIDATOS_FORMA_PAGO = (
    "id",
    "descripcion",
    "activo",
    "metodo_pago_dian",
    "codigo_externo",
    "para_ventas",
    "para_compras",
    "es_efectivo",
)

_CANDIDATOS_VENDEDOR = (
    "id",
    "nombre",
    "identificacion",
    "telefono",
    "email",
    "porcentaje_comision",
    "codigo_externo",
    "activo",
)


def serializar_forma_pago(
    forma: FormaDePago,
    db_alias: str | None = None,
) -> dict[str, Any]:
    alias = db_alias or router.db_for_read(FormaDePago)
    cols = campos_disponibles(
        alias,
        FormaDePago._meta.db_table,
        ("para_ventas", "para_compras", "es_efectivo", "codigo_externo"),
    )

    fila: dict[str, Any] = {
        "id": forma.id,
        "descripcion": forma.descripcion,
        "metodo_pago_dian": _METODO_PAGO.get(
            forma.metodo_pago_dian, str(forma.metodo_pago_dian)
        ),
    }

    if "codigo_externo" in cols:
        fila["codigo_externo"] = forma.codigo_externo or ""
    if "para_ventas" in cols:
        fila["para_ventas"] = forma.para_ventas
    if "para_compras" in cols:
        fila["para_compras"] = forma.para_compras
    if "es_efectivo" in cols:
        fila["es_efectivo"] = forma.es_efectivo

    return fila


def listar_formas_pago(
    *,
    solo_activas: bool = True,
    para_ventas: bool | None = None,
    para_compras: bool | None = None,
    texto: str = "",
) -> QuerySet[FormaDePago]:
    db_alias = router.db_for_read(FormaDePago)
    consulta = FormaDePago.objects.only(
        *filtrar_only(FormaDePago, db_alias, _CANDIDATOS_FORMA_PAGO)
    ).order_by("descripcion")

    if solo_activas:
        consulta = consulta.filter(activo=True)
    if para_ventas is not None:
        consulta = consulta.filter(para_ventas=para_ventas)
    if para_compras is not None:
        consulta = consulta.filter(para_compras=para_compras)
    if texto:
        consulta = consulta.filter(descripcion__icontains=texto)

    return consulta


def serializar_vendedor(
    vendedor: Vendedores, db_alias: str | None = None
) -> dict[str, Any]:
    alias = db_alias or router.db_for_read(Vendedores)
    cols = campos_disponibles(
        alias,
        Vendedores._meta.db_table,
        (
            "identificacion",
            "telefono",
            "email",
            "porcentaje_comision",
            "codigo_externo",
        ),
    )

    fila: dict[str, Any] = {"id": vendedor.id, "nombre": vendedor.nombre}

    if "identificacion" in cols:
        fila["identificacion"] = vendedor.identificacion or ""
    if "telefono" in cols:
        fila["telefono"] = vendedor.telefono or ""
    if "email" in cols:
        fila["email"] = vendedor.email or ""
    if "porcentaje_comision" in cols:
        fila["porcentaje_comision"] = float(vendedor.porcentaje_comision)
    if "codigo_externo" in cols:
        fila["codigo_externo"] = vendedor.codigo_externo or ""

    return fila


def listar_vendedores(
    *,
    solo_activos: bool = True,
    texto: str = "",
) -> QuerySet[Vendedores]:
    db_alias = router.db_for_read(Vendedores)
    consulta = Vendedores.objects.only(
        *filtrar_only(Vendedores, db_alias, _CANDIDATOS_VENDEDOR)
    ).order_by("nombre")

    if solo_activos:
        consulta = consulta.filter(activo=True)
    if texto:
        consulta = consulta.filter(nombre__icontains=texto)

    return consulta
