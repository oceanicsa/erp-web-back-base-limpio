"""Consultas de solo lectura sobre terceros."""

from __future__ import annotations

from typing import Any

from django.db import router
from django.db.models import Q, QuerySet

from ewoa.common.models.tercero import Tercero
from ewoa.mcp.utils.db_schema import campos_disponibles, filtrar_only

_CANDIDATOS_TERCERO = (
    "id",
    "identificacion",
    "descripcion",
    "nombre_1",
    "nombre_2",
    "apellido_1",
    "apellido_2",
    "es_cliente",
    "es_proveedor",
    "ciudad_id",
    "ciudad__descripcion",
    "vendedor_id",
    "vendedor__nombre",
    "tipo_identificacion_id",
    "tipo_identificacion__descripcion",
    "actividad_economica_id",
    "actividad_economica__descripcion",
    "forma_de_pago_predeterminada_id",
    "forma_de_pago_predeterminada__descripcion",
    "pagina_web",
    "responsable_de_iva",
)


def _campos_tercero_only(db_alias: str) -> tuple[str, ...]:
    return filtrar_only(Tercero, db_alias, _CANDIDATOS_TERCERO)


def _consulta_base(db_alias: str | None = None) -> QuerySet[Tercero]:
    alias = db_alias or router.db_for_read(Tercero)
    return Tercero.objects.select_related(
        "ciudad",
        "vendedor",
        "tipo_identificacion",
        "actividad_economica",
        "forma_de_pago_predeterminada",
    ).only(*_campos_tercero_only(alias))


def buscar(
    texto: str = "",
    *,
    tipo: str = "ambos",
    ciudad_id: int | None = None,
    vendedor_id: int | None = None,
) -> QuerySet[Tercero]:
    consulta = _consulta_base()
    alias = consulta.db
    tercero_cols = campos_disponibles(
        alias,
        Tercero._meta.db_table,
        ("es_cliente", "es_proveedor"),
    )

    if tipo == "cliente" and "es_cliente" in tercero_cols:
        consulta = consulta.filter(es_cliente=True)
    elif tipo == "proveedor" and "es_proveedor" in tercero_cols:
        consulta = consulta.filter(es_proveedor=True)

    if ciudad_id is not None:
        consulta = consulta.filter(ciudad_id=ciudad_id)
    if vendedor_id is not None:
        consulta = consulta.filter(vendedor_id=vendedor_id)

    if texto:
        filtros_texto = campos_disponibles(
            alias,
            Tercero._meta.db_table,
            (
                "identificacion",
                "descripcion",
                "nombre_1",
                "nombre_2",
                "apellido_1",
                "apellido_2",
            ),
        )
        condicion = Q()
        for campo in filtros_texto:
            condicion |= Q(**{f"{campo}__icontains": texto})
        if condicion:
            consulta = consulta.filter(condicion)

    return consulta.order_by("descripcion", "identificacion")


def listar_todos() -> QuerySet[Tercero]:
    return _consulta_base().order_by("descripcion", "identificacion")


def obtener_por_id(tercero_id: int) -> Tercero | None:
    return _consulta_base().filter(pk=tercero_id).first()


def serializar_tercero(
    tercero: Tercero,
    db_alias: str | None = None,
    *,
    incluir_detalle: bool = False,
) -> dict[str, Any]:
    alias = db_alias or router.db_for_read(Tercero)
    cols = campos_disponibles(
        alias,
        Tercero._meta.db_table,
        ("es_cliente", "es_proveedor", "responsable_de_iva", "pagina_web"),
    )

    fila: dict[str, Any] = {
        "id": tercero.id,
        "identificacion": tercero.identificacion,
        "razon_social": tercero.descripcion,
        "nombre_completo": tercero.nombre_completo,
        "ciudad": tercero.ciudad.descripcion if tercero.ciudad else "",
        "ciudad_id": tercero.ciudad_id,
        "vendedor": tercero.vendedor.nombre if tercero.vendedor else "",
        "vendedor_id": tercero.vendedor_id,
    }

    if "es_cliente" in cols:
        fila["es_cliente"] = tercero.es_cliente
    if "es_proveedor" in cols:
        fila["es_proveedor"] = tercero.es_proveedor

    if incluir_detalle:
        if tercero.tipo_identificacion:
            fila["tipo_identificacion"] = tercero.tipo_identificacion.descripcion
        if tercero.actividad_economica:
            fila["actividad_economica"] = tercero.actividad_economica.descripcion
        if tercero.forma_de_pago_predeterminada:
            fila["forma_pago_predeterminada"] = (
                tercero.forma_de_pago_predeterminada.descripcion
            )
        if "responsable_de_iva" in cols:
            fila["responsable_de_iva"] = tercero.responsable_de_iva
        if "pagina_web" in cols and tercero.pagina_web:
            fila["pagina_web"] = tercero.pagina_web

    return fila
