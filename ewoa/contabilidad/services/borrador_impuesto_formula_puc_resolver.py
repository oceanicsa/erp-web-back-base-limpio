"""
Resolución de referencias PUC en fórmulas — cuentas sueltas, mayores y rangos.

Sintaxis de rango (HU-BI-001): ``4135..4175`` suma los saldos de todas las cuentas
**detalle** activas con ``desde <= cuenta_contable <= hasta`` (orden lexicográfico).

Las cuentas sueltas (p. ej. ``4135`` mayor) siguen expandiendo hijas detalle al calcular.

Naturaleza forzada por referencia:
    - ``@4135`` / ``4135``: usa naturaleza del PUC.
    - ``@4135:D`` / ``4135:D``: neto débito (débitos − créditos ≥ 0).
    - ``@4135:C`` / ``4135:C``: neto crédito (créditos − débitos ≥ 0).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from ewoa.contabilidad.errors.errores_borrador_impuesto import (
    BorradorImpuestoFormulaInvalidaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices

_TOKEN_CUENTA = re.compile(r"(?<!\d)(\d{4,10})(?!\d)")
_TOKEN_CUENTA_EXPLICITA = re.compile(r"@(\d{4,10})(?::([DC]))?", re.IGNORECASE)
_TOKEN_CUENTA_SUELTA_CON_NATURALEZA = re.compile(
    r"(?<![\d:])(\d{4,10}):([DC])(?!\d)",
    re.IGNORECASE,
)
_RANGO_PUC = re.compile(
    r"(?<!\d)(\d{4,10})\.\.(\d{4,10})(?::([DC]))?(?!\d)", re.IGNORECASE
)
_PATRON_REFERENCIA_EXPLICITA = re.compile(r"@(\d{4,10})(?::([DC]))?", re.IGNORECASE)
_PATRON_REFERENCIA_SUELTA = re.compile(
    r"(?<![\d:])(\d{4,10})(?::([DC]))?(?!\d)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ReferenciaCuenta:
    """Referencia PUC en fórmula con naturaleza opcional forzada."""

    codigo: str
    naturaleza_forzada: str | None = None

    def clave_saldo(self) -> str:
        if self.naturaleza_forzada:
            return f"{self.codigo}:{self.naturaleza_forzada}"
        return self.codigo


def _normalizar_naturaleza(valor: str | None) -> str | None:
    if not valor:
        return None
    normalizada = str(valor).upper()
    if normalizada in ("D", "C"):
        return normalizada
    return None


def clave_rango_puc(
    desde: str, hasta: str, naturaleza_forzada: str | None = None
) -> str:
    """Clave sintética para cachear el saldo agregado de un rango."""
    base = f"{desde}..{hasta}"
    if naturaleza_forzada:
        return f"{base}:{naturaleza_forzada}"
    return base


def extraer_rangos_puc(formula: str) -> list[tuple[str, str, str | None]]:
    """Devuelve triples (desde, hasta, naturaleza_forzada) de rangos en la fórmula."""
    if not formula:
        return []
    return [
        (desde, hasta, _normalizar_naturaleza(naturaleza))
        for desde, hasta, naturaleza in _RANGO_PUC.findall(str(formula))
    ]


def obtener_codigos_puc_activos() -> set[str]:
    """Códigos contables activos del PUC (cache por llamada al validador/evaluador)."""
    return set(
        PlanDeCuentas.objects.filter(activo=True).values_list(
            "cuenta_contable", flat=True
        )
    )


def extraer_referencias_cuenta(
    formula: str,
    puc_codigos: set[str] | None = None,
) -> list[ReferenciaCuenta]:
    """
    Referencias PUC en la fórmula con naturaleza forzada opcional.

    - ``@1100`` / ``@1100:D`` / ``@1100:C``
    - ``1100`` / ``1100:D`` si el código existe en PUC activo
    """
    if not formula:
        return []

    if puc_codigos is None:
        puc_codigos = obtener_codigos_puc_activos()

    referencias: list[ReferenciaCuenta] = []
    vistos: set[tuple[str, str | None]] = set()
    texto = str(formula)

    for codigo, naturaleza in _TOKEN_CUENTA_EXPLICITA.findall(texto):
        ref = ReferenciaCuenta(
            codigo=codigo,
            naturaleza_forzada=_normalizar_naturaleza(naturaleza),
        )
        clave = (ref.codigo, ref.naturaleza_forzada)
        if clave not in vistos:
            vistos.add(clave)
            referencias.append(ref)

    sin_rangos = _RANGO_PUC.sub("", texto)
    sin_explicitas = _TOKEN_CUENTA_EXPLICITA.sub("", sin_rangos)

    for codigo, naturaleza in _PATRON_REFERENCIA_SUELTA.findall(sin_explicitas):
        if codigo not in puc_codigos:
            continue
        ref = ReferenciaCuenta(
            codigo=codigo,
            naturaleza_forzada=_normalizar_naturaleza(naturaleza),
        )
        clave = (ref.codigo, ref.naturaleza_forzada)
        if clave not in vistos:
            vistos.add(clave)
            referencias.append(ref)

    return referencias


def extraer_referencias_cuenta_sueltas(
    formula: str,
    puc_codigos: set[str] | None = None,
) -> list[str]:
    """Códigos PUC únicos (sin duplicar por naturaleza) — compatibilidad legacy."""
    codigos: list[str] = []
    vistos: set[str] = set()
    for ref in extraer_referencias_cuenta(formula, puc_codigos):
        if ref.codigo not in vistos:
            vistos.add(ref.codigo)
            codigos.append(ref.codigo)
    return codigos


def extraer_tokens_cuenta_sueltas(formula: str) -> list[str]:
    """Códigos PUC sueltos referenciados como cuentas (excluye rangos y cifras)."""
    return extraer_referencias_cuenta_sueltas(formula)


def cuentas_detalle_en_rango_puc(desde: str, hasta: str) -> list[str]:
    """Lista códigos detalle activos dentro del intervalo inclusive."""
    if desde > hasta:
        return []
    return list(
        PlanDeCuentas.objects.filter(
            activo=True,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable__gte=desde,
            cuenta_contable__lte=hasta,
        )
        .order_by("cuenta_contable")
        .values_list("cuenta_contable", flat=True)
    )


def validar_rango_puc(desde: str, hasta: str) -> None:
    """
    Valida que el rango tenga extremos en el PUC y al menos una cuenta detalle.

    Raises:
        BorradorImpuestoFormulaInvalidaError: Rango inválido o vacío.
    """
    if len(desde) != len(hasta):
        raise BorradorImpuestoFormulaInvalidaError(
            f"El rango '{desde}..{hasta}' es inválido "
            "(los extremos deben tener la misma longitud).",
            cuenta=f"{desde}..{hasta}",
        )
    if desde > hasta:
        raise BorradorImpuestoFormulaInvalidaError(
            f"El rango '{desde}..{hasta}' es inválido (el inicio debe ser menor o igual al fin).",
            cuenta=f"{desde}..{hasta}",
        )
    for codigo in (desde, hasta):
        if not PlanDeCuentas.objects.filter(
            cuenta_contable=codigo, activo=True
        ).exists():
            raise BorradorImpuestoFormulaInvalidaError(
                f"La cuenta contable '{codigo}' del rango no existe en el plan de cuentas.",
                cuenta=codigo,
            )
    if not cuentas_detalle_en_rango_puc(desde, hasta):
        raise BorradorImpuestoFormulaInvalidaError(
            f"El rango '{desde}..{hasta}' no contiene cuentas detalle activas.",
            cuenta=f"{desde}..{hasta}",
        )


def saldo_agregado_cuentas_detalle(
    codigos: list[str],
    *,
    anio: int,
    mes: int,
    naturaleza_forzada: str | None = None,
) -> Decimal:
    """Suma movimiento neto del período (débitos/créditos × naturaleza, ≥ 0)."""
    from ewoa.contabilidad.services.borrador_impuesto_saldo_cuenta_service import (
        BorradorImpuestoSaldoCuentaService,
    )

    if not codigos:
        return Decimal("0")
    cuenta_ids = list(
        PlanDeCuentas.objects.filter(
            cuenta_contable__in=codigos,
            activo=True,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        ).values_list("id", flat=True)
    )
    return BorradorImpuestoSaldoCuentaService._neto_cuentas_detalle(
        cuenta_ids,
        anio=anio,
        mes=mes,
        naturaleza_forzada=naturaleza_forzada,
    )


def saldo_rango_puc(
    desde: str,
    hasta: str,
    *,
    anio: int,
    mes: int,
    naturaleza_forzada: str | None = None,
) -> Decimal:
    """Saldo total de todas las cuentas detalle en el rango PUC."""
    return saldo_agregado_cuentas_detalle(
        cuentas_detalle_en_rango_puc(desde, hasta),
        anio=anio,
        mes=mes,
        naturaleza_forzada=naturaleza_forzada,
    )
