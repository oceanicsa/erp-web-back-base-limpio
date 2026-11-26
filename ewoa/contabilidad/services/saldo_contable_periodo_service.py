"""Copia de saldos contables al abrir un período (incluye mes 13 de cierre)."""

from __future__ import annotations

from decimal import Decimal

from ewoa.contabilidad.models.saldo_contable import SaldoContable


class SaldoContablePeriodoService:
    """Arrastre de saldos contables entre períodos calendario y mes 13."""

    @staticmethod
    def saldo_final_periodo(saldo: SaldoContable) -> Decimal:
        return saldo.saldo_anterior + saldo.total_debitos - saldo.total_creditos

    @staticmethod
    def copiar_entre_periodos(
        anio_origen: int,
        mes_origen: int,
        anio_destino: int,
        mes_destino: int,
    ) -> int:
        saldos_origen = SaldoContable.objects.filter(
            anio=anio_origen,
            mes=mes_origen,
        )
        nuevos = []
        for saldo in saldos_origen:
            saldo_cierre = SaldoContablePeriodoService.saldo_final_periodo(saldo)
            if saldo_cierre == Decimal("0"):
                continue
            nuevos.append(
                SaldoContable(
                    anio=anio_destino,
                    mes=mes_destino,
                    cuenta_contable=saldo.cuenta_contable,
                    tercero=saldo.tercero,
                    centro_costo=saldo.centro_costo,
                    saldo_anterior=saldo_cierre,
                    total_debitos=Decimal("0"),
                    total_creditos=Decimal("0"),
                )
            )
        if nuevos:
            SaldoContable.objects.bulk_create(nuevos, ignore_conflicts=False)
        return len(nuevos)

    @staticmethod
    def procesar_apertura(anio: int, mes: int) -> int:
        """
        Pasa saldos al período que se abre según reglas de contabilidad.

        - Mes 2-11: período anterior (mismo año) → mes abierto.
        - Mes 12: mes 11 → 12 y mes 12 → 13 (el 13 debe existir como período).
        - Mes 1: mes 13 del año anterior → mes 1.
        """
        if mes == 1:
            return SaldoContablePeriodoService.copiar_entre_periodos(
                anio - 1, 13, anio, 1
            )
        if mes == 12:
            copiados = SaldoContablePeriodoService.copiar_entre_periodos(
                anio, 11, anio, 12
            )
            copiados += SaldoContablePeriodoService.copiar_entre_periodos(
                anio, 12, anio, 13
            )
            return copiados
        if 2 <= mes <= 11:
            return SaldoContablePeriodoService.copiar_entre_periodos(
                anio, mes - 1, anio, mes
            )
        return 0
