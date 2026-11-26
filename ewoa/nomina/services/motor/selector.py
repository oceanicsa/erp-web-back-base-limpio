"""Lookup de valores de ley y tablas de rango con vigencia por fecha."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ewoa.nomina.errors.errores_nomina import NominaValorLeyFaltanteError
from ewoa.nomina.models import TablaRangoLey, ValorLey


class ValorLeySelector:
    @staticmethod
    def fila_vigente(codigo: str, fecha_proceso: date) -> ValorLey:
        row = (
            ValorLey.objects.filter(
                codigo=codigo, fecha__lte=fecha_proceso, activo=True
            )
            .order_by("-fecha")
            .first()
        )
        if row is None:
            raise NominaValorLeyFaltanteError(codigo, fecha_proceso)
        return row

    @staticmethod
    def vigente(codigo: str, fecha_proceso: date) -> Decimal:
        fila = ValorLeySelector.fila_vigente(codigo, fecha_proceso)
        return Decimal(fila.valor)

    @staticmethod
    def vigentes(codigos, fecha_proceso: date) -> dict[str, Decimal]:
        """Un valor vigente por código, con una sola lectura."""
        filas = ValorLey.objects.filter(
            codigo__in=tuple(codigos),
            fecha__lte=fecha_proceso,
            activo=True,
        ).order_by("codigo", "-fecha")
        encontrados: dict[str, Decimal] = {}
        for fila in filas:
            encontrados.setdefault(fila.codigo, Decimal(fila.valor))
        for codigo in codigos:
            if codigo not in encontrados:
                raise NominaValorLeyFaltanteError(codigo, fecha_proceso)
        return encontrados

    @staticmethod
    def vigente_opcional(codigo: str, fecha_proceso: date) -> Decimal | None:
        try:
            fila = ValorLeySelector.fila_vigente(codigo, fecha_proceso)
        except NominaValorLeyFaltanteError:
            return None
        return Decimal(fila.valor)


class TablaRangoSelector:
    @staticmethod
    def rangos(codigo: str, fecha_proceso: date) -> list[TablaRangoLey]:
        fechas = (
            TablaRangoLey.objects.filter(
                codigo=codigo, fecha__lte=fecha_proceso, activo=True
            )
            .order_by("-fecha")
            .values_list("fecha", flat=True)
        )
        fecha_vigente = fechas.first()
        if fecha_vigente is None:
            return []
        return list(
            TablaRangoLey.objects.filter(
                codigo=codigo, fecha=fecha_vigente, activo=True
            ).order_by("cant_smmlv")
        )
