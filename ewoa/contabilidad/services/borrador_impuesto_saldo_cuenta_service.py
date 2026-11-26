"""
Saldos PUC para el motor de cálculo del borrador de impuestos (Fase 2).

Para el período (año/mes) definido toma la sumatoria de débitos y de créditos
en ``cte_saldo_contable`` (sin saldo anterior). Según la naturaleza de la cuenta:

- Débito: ``débitos − créditos``
- Crédito: ``créditos − débitos``

Si la diferencia es negativa, el valor usado en la fórmula es ``0``.
Las cuentas **mayor** se expanden a sus hijas detalle.
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Sum

from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.utils.puc_cuenta import ids_detalle_para_saldos


def _movimiento_neto_por_naturaleza(
    *,
    total_debitos: Decimal,
    total_creditos: Decimal,
    naturaleza: str,
) -> Decimal:
    """Aplica naturaleza y recorta negativos a cero."""
    if naturaleza == NaturalezaChoices.CREDITO:
        neto = total_creditos - total_debitos
    else:
        neto = total_debitos - total_creditos
    if neto < 0:
        return Decimal("0")
    return neto.quantize(Decimal("0.01"))


class BorradorImpuestoSaldoCuentaService:
    """Resolución de saldos contables por código PUC y período."""

    @staticmethod
    def _ids_detalle_por_codigo(codigo: str) -> set[int]:
        """Ids de cuentas detalle bajo el código PUC (mayor o detalle)."""
        cuenta = PlanDeCuentas.objects.filter(
            cuenta_contable=codigo,
            activo=True,
        ).first()
        if cuenta is None:
            return set()
        if cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
            return {cuenta.id}
        return ids_detalle_para_saldos([cuenta.id])

    @staticmethod
    def _clave_cache(codigo_cuenta: str, naturaleza_forzada: str | None = None) -> str:
        if naturaleza_forzada:
            return f"{codigo_cuenta}:{naturaleza_forzada}"
        return codigo_cuenta

    @classmethod
    def saldo_final_cuenta(
        cls,
        *,
        codigo_cuenta: str,
        anio: int,
        mes: int,
        naturaleza_forzada: str | None = None,
        cache: dict[str, Decimal] | None = None,
    ) -> Decimal:
        """
        Movimiento neto del período para un código PUC.

        Suma ``total_debitos`` / ``total_creditos`` del mes (todos los terceros y
        centros). Aplica naturaleza por cada cuenta detalle y recorta a ≥ 0.
        Si la cuenta es mayor, suma el neto de todas las hijas detalle activas.

        Args:
            codigo_cuenta: Código contable (4–10 dígitos).
            anio / mes: Período definido (mes 1–12).
            cache: Mapa opcional código → saldo para reutilizar en un lote.

        Returns:
            Neto ≥ 0; ``Decimal('0')`` si no hay movimientos o la cuenta no existe.
        """
        clave = cls._clave_cache(codigo_cuenta, naturaleza_forzada)
        if cache is not None and clave in cache:
            return cache[clave]

        cuenta_ids = cls._ids_detalle_por_codigo(codigo_cuenta)
        saldo = cls._neto_cuentas_detalle(
            cuenta_ids,
            anio=anio,
            mes=mes,
            naturaleza_forzada=naturaleza_forzada,
        )

        if cache is not None:
            cache[clave] = saldo
        return saldo

    @classmethod
    def _neto_cuentas_detalle(
        cls,
        cuenta_ids: set[int] | list[int],
        *,
        anio: int,
        mes: int,
        naturaleza_forzada: str | None = None,
    ) -> Decimal:
        """Suma netos por naturaleza de un conjunto de cuentas detalle."""
        if not cuenta_ids:
            return Decimal("0")

        naturalezas = {
            row["id"]: row["naturaleza"]
            for row in PlanDeCuentas.objects.filter(id__in=cuenta_ids).values(
                "id", "naturaleza"
            )
        }
        total = Decimal("0")
        for cuenta_id in cuenta_ids:
            agregado = SaldoContable.objects.filter(
                anio=anio,
                mes=mes,
                cuenta_contable_id=cuenta_id,
            ).aggregate(
                debitos=Sum("total_debitos"),
                creditos=Sum("total_creditos"),
            )
            debitos = agregado["debitos"] or Decimal("0")
            creditos = agregado["creditos"] or Decimal("0")
            naturaleza = naturaleza_forzada or naturalezas.get(
                cuenta_id, NaturalezaChoices.DEBITO
            )
            total += _movimiento_neto_por_naturaleza(
                total_debitos=debitos,
                total_creditos=creditos,
                naturaleza=naturaleza,
            )
        return total.quantize(Decimal("0.01"))

    @classmethod
    def cargar_saldos_formulas(
        cls,
        *,
        formulas: list[str],
        anio: int,
        mes: int,
    ) -> dict[str, Decimal]:
        """
        Precarga saldos de todos los códigos PUC referenciados en un lote de fórmulas.

        Returns:
            Diccionario código de cuenta → saldo neto del período.
        """
        from ewoa.contabilidad.services.borrador_impuesto_formula_puc_resolver import (
            ReferenciaCuenta,
            clave_rango_puc,
            extraer_rangos_puc,
            extraer_referencias_cuenta,
        )

        referencias: dict[tuple[str, str | None], ReferenciaCuenta] = {}
        rangos: dict[tuple[str, str, str | None], tuple[str, str, str | None]] = {}

        for formula in formulas:
            for ref in extraer_referencias_cuenta(formula):
                clave = (ref.codigo, ref.naturaleza_forzada)
                referencias[clave] = ref
            for desde, hasta, naturaleza in extraer_rangos_puc(formula):
                clave_rango = (desde, hasta, naturaleza)
                rangos[clave_rango] = (desde, hasta, naturaleza)

        cache: dict[str, Decimal] = {}

        for ref in sorted(
            referencias.values(),
            key=lambda item: len(item.codigo),
            reverse=True,
        ):
            cls.saldo_final_cuenta(
                codigo_cuenta=ref.codigo,
                anio=anio,
                mes=mes,
                naturaleza_forzada=ref.naturaleza_forzada,
                cache=cache,
            )

        for desde, hasta, naturaleza in rangos.values():
            from ewoa.contabilidad.services.borrador_impuesto_formula_puc_resolver import (
                saldo_rango_puc,
            )

            cache[clave_rango_puc(desde, hasta, naturaleza)] = saldo_rango_puc(
                desde,
                hasta,
                anio=anio,
                mes=mes,
                naturaleza_forzada=naturaleza,
            )

        return cache
