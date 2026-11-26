"""Resuelve tipo_inventario (tipo de contabilización) por nombre en creación."""

from __future__ import annotations

from typing import Any

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.fk_resolver_service import (
    _normalizar_texto_busqueda,
    es_fk_numerica,
)
from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)

_ALIASES_TIPO: tuple[tuple[str, str], ...] = (
    ("tipo_contabilizacion", "tipo_inventario"),
    ("tipo_contabilizacion_nombre", "tipo_inventario"),
    ("tipo_inventario_nombre", "tipo_inventario"),
)


def _textos_equivalentes(a: str, b: str) -> bool:
    na = _normalizar_texto_busqueda(a).lower().strip()
    nb = _normalizar_texto_busqueda(b).lower().strip()
    if not na or not nb:
        return False
    return na == nb or na in nb or nb in na


def _mensaje_tipo_no_resuelto(texto: str) -> str:
    return (
        f"No encontré el tipo de contabilización «{texto}». "
        "Indica el nombre exacto del catálogo (por ejemplo Mercancía, "
        "Servicio o Materia prima)."
    )


def _mensaje_varios(texto: str, tipos: list[TipoDeInventario]) -> str:
    opciones = ", ".join(f"«{t.descripcion}»" for t in tipos[:5])
    return (
        f"Hay varios tipos de contabilización parecidos a «{texto}»: "
        f"{opciones}. Indica cuál con el nombre completo."
    )


def _buscar_por_descripcion(texto: str) -> list[TipoDeInventario]:
    texto = str(texto or "").strip()
    if not texto:
        return []

    exactos = list(
        TipoDeInventario.objects.filter(activo=True, descripcion__iexact=texto).order_by(
            "id"
        )[:6]
    )
    if exactos:
        return exactos

    parciales = list(
        TipoDeInventario.objects.filter(
            activo=True, descripcion__icontains=texto
        ).order_by("descripcion", "id")[:6]
    )
    if parciales:
        return parciales

    norm_busqueda = _normalizar_texto_busqueda(texto).lower()
    candidatos = list(
        TipoDeInventario.objects.filter(activo=True).order_by("descripcion", "id")[:80]
    )
    return [
        t
        for t in candidatos
        if norm_busqueda
        in _normalizar_texto_busqueda(t.descripcion or "").lower()
    ][:6]


def _buscar_por_clasificacion(texto: str) -> list[TipoDeInventario]:
    for choice in TipoInventarioClasificacionChoices:
        label = str(choice.label)
        if not _textos_equivalentes(texto, label):
            continue
        return list(
            TipoDeInventario.objects.filter(
                activo=True, tipo_inventario=choice.value
            ).order_by("id")[:6]
        )
    return []


def resolver_tipo_inventario_fk(valor: Any) -> int:
    """Resuelve inp_tipo_inventario.id desde id o nombre/clasificación."""
    if valor in (None, ""):
        raise IaAccionNoEjecutableError(
            motivo=(
                "Indica el tipo de contabilización del producto "
                "(por ejemplo Mercancía o Servicio)."
            )
        )

    if es_fk_numerica(valor):
        pk = int(str(valor).strip())
        if TipoDeInventario.objects.filter(pk=pk, activo=True).exists():
            return pk

    texto = str(valor).strip()
    matches = _buscar_por_descripcion(texto)
    if not matches:
        matches = _buscar_por_clasificacion(texto)
    if not matches:
        raise IaAccionNoEjecutableError(motivo=_mensaje_tipo_no_resuelto(texto))
    if len(matches) > 1:
        raise IaAccionNoEjecutableError(motivo=_mensaje_varios(texto, matches))
    return matches[0].id


def _mover_aliases_a_tipo_inventario(raw: dict[str, Any]) -> None:
    for origen, destino in _ALIASES_TIPO:
        if origen not in raw:
            continue
        if raw.get(destino) not in (None, ""):
            raw.pop(origen, None)
            continue
        raw[destino] = raw.pop(origen)


def normalizar_tipo_inventario_en_payload(raw: dict[str, Any]) -> None:
    """
    Convierte tipo_inventario a ID (TipoDeInventario) in-place.

    Acepta id numérico, descripción del catálogo, nombre de clasificación
    (Mercancía, Servicio, …) o alias tipo_contabilizacion / *_nombre.
    """
    _mover_aliases_a_tipo_inventario(raw)
    valor = raw.get("tipo_inventario")
    if valor in (None, ""):
        return
    raw["tipo_inventario"] = resolver_tipo_inventario_fk(valor)
