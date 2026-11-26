"""
Cache tenant del listado plano de plan de cuentas (PUC).

Clave: ``contabilidad:plan_cuentas:v1:{db_alias}``, TTL 24 h.
Invalidar con ``invalidar_cache_plan_cuentas`` tras CRUD/import/delete-all.
"""

from __future__ import annotations

from typing import Callable, Iterable

from django.core.cache import cache
from django.db import connection
from django.db.models import QuerySet

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.core.tenant_transaction import resolve_tenant_db_alias

CACHE_PLAN_CUENTAS_VERSION = "v2"
CACHE_PLAN_CUENTAS_TTL = 60 * 60 * 24  # 24 h


def _db_alias(user=None) -> str:
    if user is not None:
        try:
            return resolve_tenant_db_alias(user)
        except Exception:
            pass
    return connection.alias


def cache_key_plan_cuentas(*, user=None, db_alias: str | None = None) -> str:
    alias = db_alias or _db_alias(user)
    return f"contabilidad:plan_cuentas:{CACHE_PLAN_CUENTAS_VERSION}:{alias}"


def invalidar_cache_plan_cuentas(*, user=None, db_alias: str | None = None) -> None:
    cache.delete(cache_key_plan_cuentas(user=user, db_alias=db_alias))


def expandir_queryset_con_ancestros(queryset: QuerySet) -> QuerySet:
    """
    Incluye cuentas padre necesarias para renderizar árbol parcial en búsquedas.
    """
    base = queryset.select_related("cuenta_padre")
    matched = list(base.only("id", "cuenta_padre_id"))
    if not matched:
        return PlanDeCuentas.objects.none()

    ids: set[int] = {item.id for item in matched}
    pending_padres: set[int] = {
        item.cuenta_padre_id for item in matched if item.cuenta_padre_id
    }

    while pending_padres:
        nuevos = pending_padres - ids
        if not nuevos:
            break
        padres = PlanDeCuentas.objects.filter(id__in=nuevos).only(
            "id", "cuenta_padre_id"
        )
        ids.update(nuevos)
        pending_padres = {p.cuenta_padre_id for p in padres if p.cuenta_padre_id} - ids

    return (
        PlanDeCuentas.objects.filter(id__in=ids)
        .select_related("cuenta_padre")
        .order_by("cuenta_contable")
    )


def listado_tiene_filtros(params) -> bool:
    if not params:
        return False
    if (params.get("search") or "").strip():
        return True
    for key in ("tipo_cuenta", "naturaleza", "activo", "nivel"):
        if params.get(key) not in (None, ""):
            return True
    return False


def obtener_listado_cacheado(
    user,
    queryset_factory: Callable[[], QuerySet],
    *,
    serializer_class,
) -> list[dict]:
    key = cache_key_plan_cuentas(user=user)
    cached = cache.get(key)
    db_count = PlanDeCuentas.objects.count()
    if cached is not None:
        if len(cached) != db_count:
            invalidar_cache_plan_cuentas(user=user)
        elif not cached and db_count:
            invalidar_cache_plan_cuentas(user=user)
        else:
            return list(cached)

    queryset = queryset_factory()
    data = serializer_class(queryset, many=True).data
    cache.set(key, data, CACHE_PLAN_CUENTAS_TTL)
    return list(data)


def parchear_listado_cacheado(
    user,
    *,
    agregadas: Iterable[dict] | None = None,
    actualizadas: Iterable[dict] | None = None,
    ids_eliminados: Iterable[int] | None = None,
) -> None:
    """
    Actualiza el cache en caliente tras CRUD para evitar invalidación + miss inmediato.
    Si el cache no existe, no hace nada (el próximo list reconstruirá).
    """
    key = cache_key_plan_cuentas(user=user)
    cached = cache.get(key)
    if cached is None:
        return

    por_id: dict[int, dict] = {int(row["id"]): dict(row) for row in cached}

    for row in actualizadas or ():
        por_id[int(row["id"])] = dict(row)
    for row in agregadas or ():
        por_id[int(row["id"])] = dict(row)
    for pk in ids_eliminados or ():
        por_id.pop(int(pk), None)

    data = sorted(
        por_id.values(),
        key=lambda item: str(item.get("cuenta_contable") or ""),
    )
    cache.set(key, data, CACHE_PLAN_CUENTAS_TTL)
