"""
Embudo de cuentas PUC para el prompt de contabilización IA.
"""

from __future__ import annotations

from typing import Any

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices


def _prefijos_lista(raw: str) -> list[str]:
    partes = [p.strip() for p in str(raw or "").split(",")]
    return [p for p in partes if p]


def _cuenta_en_prefijos(codigo: str, prefijos: list[str]) -> bool:
    return any(codigo.startswith(pref) for pref in prefijos)


def mapa_operacion(
    mapa_contexto: list[dict[str, Any]],
    operacion: str,
) -> dict[str, Any] | None:
    for fila in mapa_contexto:
        if str(fila.get("operacion") or "") == operacion:
            return fila
    return None


def listar_cuentas_candidatas(
    *,
    operacion: str,
    mapa_contexto: list[dict[str, Any]],
    top_k: int,
    codigos_fijas: set[str],
) -> tuple[list[dict[str, Any]], str]:
    """
    Devuelve candidatas JSON-ready y cuenta comodín de la operación.
    """
    fila_mapa = mapa_operacion(mapa_contexto, operacion) or {}
    deb = _prefijos_lista(str(fila_mapa.get("prefijos_debito") or ""))
    cred = _prefijos_lista(str(fila_mapa.get("prefijos_credito") or ""))
    comodin = str(fila_mapa.get("cuenta_comodin") or "").strip()
    prefijos = deb + cred

    qs = PlanDeCuentas.objects.filter(tipo_cuenta=TipoCuentaChoices.DETALLE)
    if prefijos:
        candidatas_qs = [
            c
            for c in qs.only(
                "id",
                "cuenta_contable",
                "descripcion",
                "naturaleza",
                "requiere_centro_costo",
                "requiere_nit",
            )
            if _cuenta_en_prefijos(c.cuenta_contable, prefijos)
            or c.cuenta_contable in codigos_fijas
        ]
    else:
        candidatas_qs = list(
            qs.only(
                "id",
                "cuenta_contable",
                "descripcion",
                "naturaleza",
                "requiere_centro_costo",
                "requiere_nit",
            )[: max(top_k, 1)]
        )

    candidatas_qs.sort(key=lambda c: c.cuenta_contable)
    salida: list[dict[str, Any]] = []
    for cuenta in candidatas_qs[:top_k]:
        salida.append(
            {
                "codigo": cuenta.cuenta_contable,
                "nombre": cuenta.descripcion,
                "naturaleza": cuenta.naturaleza,
                "exige_cc": cuenta.requiere_centro_costo,
                "exige_tercero": cuenta.requiere_nit,
                "comodin": cuenta.cuenta_contable == comodin and bool(comodin),
                "uso_90d": 0,
            }
        )
    if comodin and not any(r.get("comodin") for r in salida):
        comodin_row = PlanDeCuentas.objects.filter(
            cuenta_contable=comodin,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        ).first()
        if comodin_row:
            salida.append(
                {
                    "codigo": comodin_row.cuenta_contable,
                    "nombre": comodin_row.descripcion,
                    "naturaleza": comodin_row.naturaleza,
                    "exige_cc": comodin_row.requiere_centro_costo,
                    "exige_tercero": comodin_row.requiere_nit,
                    "comodin": True,
                    "uso_90d": 0,
                }
            )
    return salida, comodin
