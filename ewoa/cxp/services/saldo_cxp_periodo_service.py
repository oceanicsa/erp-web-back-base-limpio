"""Copia de saldos CxP al abrir un período (meses 1-12, sin mes 13)."""

from __future__ import annotations

from decimal import Decimal

from ewoa.common.models.periodo import Periodo
from ewoa.cxp.models.documento_saldo import SaldoAnticipoTerceroCxp, SaldoCxp

MES_CIERRE_CONTABLE = 13


class SaldoCxpPeriodoService:
    """Arrastre de saldos CxP entre períodos operativos."""

    @staticmethod
    def _origen_operativo(anio: int, mes: int) -> tuple[int, int]:
        if mes == 1:
            return anio - 1, 12
        return anio, mes - 1

    @staticmethod
    def copiar_entre_periodos(
        anio_origen: int,
        mes_origen: int,
        anio_destino: int,
        mes_destino: int,
    ) -> int:
        saldos_origen = SaldoCxp.objects.filter(
            anio=anio_origen,
            mes=mes_origen,
        ).exclude(saldo=Decimal("0"))

        nuevos = [
            SaldoCxp(
                anio=anio_destino,
                mes=mes_destino,
                documento=saldo.documento,
                saldo=saldo.saldo,
            )
            for saldo in saldos_origen
        ]
        if nuevos:
            SaldoCxp.objects.bulk_create(nuevos, ignore_conflicts=False)
        return len(nuevos)

    @staticmethod
    def copiar_anticipos_entre_periodos(
        anio_origen: int,
        mes_origen: int,
        anio_destino: int,
        mes_destino: int,
    ) -> int:
        saldos_origen = SaldoAnticipoTerceroCxp.objects.filter(
            anio=anio_origen,
            mes=mes_origen,
        ).exclude(saldo=Decimal("0"))

        nuevos = [
            SaldoAnticipoTerceroCxp(
                anio=anio_destino,
                mes=mes_destino,
                tercero=saldo.tercero,
                saldo=saldo.saldo,
            )
            for saldo in saldos_origen
        ]
        if nuevos:
            SaldoAnticipoTerceroCxp.objects.bulk_create(nuevos, ignore_conflicts=False)
        return len(nuevos)

    @staticmethod
    def procesar_apertura(anio: int, mes: int) -> int:
        """
        Pasa saldos CxP y anticipos por tercero al período que se abre.

        - Mes 2-11: período anterior (mismo año) → mes abierto.
        - Mes 12: mes 11 → 12.
        - Mes 1: diciembre del año anterior → enero.
        """
        if mes == MES_CIERRE_CONTABLE or not (1 <= mes <= 12):
            return 0

        anio_origen, mes_origen = SaldoCxpPeriodoService._origen_operativo(anio, mes)
        if not Periodo.objects.filter(anio=anio_origen, mes=mes_origen).exists():
            return 0

        copiados = SaldoCxpPeriodoService.copiar_entre_periodos(
            anio_origen, mes_origen, anio, mes
        )
        copiados += SaldoCxpPeriodoService.copiar_anticipos_entre_periodos(
            anio_origen, mes_origen, anio, mes
        )
        return copiados
