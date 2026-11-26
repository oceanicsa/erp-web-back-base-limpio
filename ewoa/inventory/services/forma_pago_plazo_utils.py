"""Plazos efectivos de forma de pago (CxC/CxP e interfaz al pagar)."""

from __future__ import annotations

from collections.abc import Iterable

from django.db.models import Max

from ewoa.inventory.models.forma_pago import (
    FormaDePago,
    FormaDePagoPlazo,
    ValoresMetodoDePagoDian,
)

# Alineado con poblar_forma_pago_plazo_credito.sql cuando no hay filas de plazo.
_DIAS_DEFAULT_CREDITO = 30


def max_dias_plazo_forma_pago(forma_pago_id: int | None) -> int:
    """
    Máximo plazo en días de la forma de pago.

    Si no hay filas en ``ttp_forma_pago_plazo`` (o el máximo es 0) y la forma es
    Crédito DIAN (o descripción exacta «Crédito»), usa 30 días.
    """
    if not forma_pago_id:
        return 0

    agg = FormaDePagoPlazo.objects.filter(forma_de_pago_id=forma_pago_id).aggregate(
        m=Max("plazo")
    )
    max_dias = int(agg["m"] or 0)
    if max_dias > 0:
        return max_dias

    try:
        forma = FormaDePago.objects.only("metodo_pago_dian", "descripcion").get(
            pk=forma_pago_id
        )
    except FormaDePago.DoesNotExist:
        return 0

    if forma.metodo_pago_dian == ValoresMetodoDePagoDian.CREDITO:
        return _DIAS_DEFAULT_CREDITO

    desc = (forma.descripcion or "").strip().casefold()
    if desc in {"crédito", "credito"}:
        return _DIAS_DEFAULT_CREDITO

    return 0


def map_max_dias_plazo_forma_pago(
    forma_pago_ids: Iterable[int | None],
) -> dict[int, int]:
    """Máximo plazo por forma de pago (evita N+1 en cuadre de caja)."""
    ids = sorted({int(i) for i in forma_pago_ids if i})
    if not ids:
        return {}

    plazos = {
        row["forma_de_pago_id"]: int(row["m"] or 0)
        for row in FormaDePagoPlazo.objects.filter(forma_de_pago_id__in=ids)
        .values("forma_de_pago_id")
        .annotate(m=Max("plazo"))
    }
    sin_plazo = [fid for fid in ids if plazos.get(fid, 0) <= 0]
    credito_por_id: dict[int, int] = {}
    if sin_plazo:
        for forma in FormaDePago.objects.filter(pk__in=sin_plazo).only(
            "id", "metodo_pago_dian", "descripcion"
        ):
            if forma.metodo_pago_dian == ValoresMetodoDePagoDian.CREDITO:
                credito_por_id[forma.pk] = _DIAS_DEFAULT_CREDITO
                continue
            desc = (forma.descripcion or "").strip().casefold()
            if desc in {"crédito", "credito"}:
                credito_por_id[forma.pk] = _DIAS_DEFAULT_CREDITO

    out: dict[int, int] = {}
    for fid in ids:
        max_dias = plazos.get(fid, 0)
        if max_dias > 0:
            out[fid] = max_dias
        else:
            out[fid] = credito_por_id.get(fid, 0)
    return out
