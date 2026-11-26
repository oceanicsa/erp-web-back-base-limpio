"""Utilidades PUC: nivel jerárquico y expansión mayor → detalle."""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices

NIVELES_LONGITUD_PUC = (1, 2, 4, 6, 8, 10)
PUC_LONGITUD_COMPARACION = 10


def normalizar_codigo_cuenta_puc(valor: Any) -> str:
    """Texto PUC; Excel numérico (1 → 1.0) rompe orden padre/hijo."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return str(valor).strip()
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float) and valor == int(valor):
        return str(int(valor))
    texto = str(valor).strip()
    if texto.endswith(".0") and texto[:-2].isdigit():
        return texto[:-2]
    return texto


def clave_orden_importacion_puc(codigo: str) -> tuple[int, str]:
    normalizado = normalizar_codigo_cuenta_puc(codigo)
    return (len(normalizado), normalizado)


def ordenar_staging_plan_de_cuentas(instances: list) -> None:
    instances.sort(
        key=lambda inst: clave_orden_importacion_puc(
            getattr(inst, "cuenta_contable", "")
        )
    )


def nivel_cuenta_puc(codigo: str) -> int:
    """Nivel PUC (1..6) según longitud del código contable."""
    longitud = len(codigo or "")
    for idx, tope in enumerate(NIVELES_LONGITUD_PUC, start=1):
        if longitud <= tope:
            return idx
    return 6


def cuenta_visible_nivel(codigo: str, nivel_max: int) -> bool:
    return nivel_cuenta_puc(codigo) <= nivel_max


def codigo_puc_para_comparacion(codigo: str, relleno: str) -> str:
    return (codigo or "").strip().ljust(PUC_LONGITUD_COMPARACION, relleno)


def codigo_puc_en_rango(codigo: str, codigo_inicial: str, codigo_final: str) -> bool:
    """True si el código PUC cae entre inicial y final (inclusive)."""
    codigo_cmp = codigo_puc_para_comparacion(codigo, "0")
    ini_cmp = codigo_puc_para_comparacion(codigo_inicial, "0")
    fin_cmp = codigo_puc_para_comparacion(codigo_final, "9")
    return ini_cmp <= codigo_cmp <= fin_cmp


def filtrar_queryset_rango_puc(
    queryset: QuerySet[PlanDeCuentas],
    codigo_inicial: str,
    codigo_final: str,
) -> QuerySet[PlanDeCuentas]:
    """Filtra cuentas cuyo código está en el rango PUC indicado."""
    ini_cmp = codigo_puc_para_comparacion(codigo_inicial, "0")
    fin_cmp = codigo_puc_para_comparacion(codigo_final, "9")
    ids = [
        cuenta.id
        for cuenta in queryset.order_by("cuenta_contable").only("id", "cuenta_contable")
        if ini_cmp
        <= codigo_puc_para_comparacion(cuenta.cuenta_contable, "0")
        <= fin_cmp
    ]
    return PlanDeCuentas.objects.filter(id__in=ids).order_by("cuenta_contable")


def expandir_cuentas_detalle(
    cuenta_ids: list[int] | tuple[int, ...]
) -> list[PlanDeCuentas]:
    """Cuentas de movimiento bajo las raíces indicadas (mayor o detalle)."""
    if not cuenta_ids:
        return []
    raices = list(
        PlanDeCuentas.objects.filter(pk__in=cuenta_ids).order_by("cuenta_contable")
    )
    resultado: list[PlanDeCuentas] = []
    vistos: set[int] = set()
    for raiz in raices:
        if raiz.tipo_cuenta == TipoCuentaChoices.DETALLE:
            if raiz.id not in vistos:
                resultado.append(raiz)
                vistos.add(raiz.id)
            continue
        detalles = PlanDeCuentas.objects.filter(
            cuenta_contable__startswith=raiz.cuenta_contable,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        ).order_by("cuenta_contable")
        for cuenta in detalles:
            if cuenta.id not in vistos:
                resultado.append(cuenta)
                vistos.add(cuenta.id)
    return resultado


def ids_detalle_para_saldos(cuenta_ids: list[int] | tuple[int, ...]) -> set[int]:
    return {c.id for c in expandir_cuentas_detalle(cuenta_ids)}


def expandir_cuentas_arbol(
    cuenta_ids: list[int] | tuple[int, ...]
) -> list[PlanDeCuentas]:
    """Raíces seleccionadas y todos los descendientes por prefijo PUC."""
    if not cuenta_ids:
        return []
    raices = list(
        PlanDeCuentas.objects.filter(pk__in=cuenta_ids).order_by("cuenta_contable")
    )
    resultado: list[PlanDeCuentas] = []
    vistos: set[int] = set()
    for raiz in raices:
        descendientes = PlanDeCuentas.objects.filter(
            cuenta_contable__startswith=raiz.cuenta_contable,
        ).order_by("cuenta_contable")
        for cuenta in descendientes:
            if cuenta.id not in vistos:
                resultado.append(cuenta)
                vistos.add(cuenta.id)
    return resultado


def filtro_q_cuentas_contables(
    cuenta_ids: tuple[int, ...], *, campo_cuenta_id: str = "cuenta_contable_id"
) -> Q:
    """Filtro OR para cuentas mayor (prefijo) o detalle (id exacto)."""
    if not cuenta_ids:
        return Q()
    raices = PlanDeCuentas.objects.filter(pk__in=cuenta_ids)
    relacion = campo_cuenta_id.removesuffix("_id")
    cond = Q()
    for cuenta in raices:
        if cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
            cond |= Q(**{campo_cuenta_id: cuenta.id})
        else:
            cond |= Q(
                **{f"{relacion}__cuenta_contable__startswith": cuenta.cuenta_contable}
            )
    return cond
