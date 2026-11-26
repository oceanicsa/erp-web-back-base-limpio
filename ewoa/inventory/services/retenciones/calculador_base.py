# -*- coding: utf-8 -*-
"""Calculador de base (UVT / bases mínimas). Capa reemplazable.

Siguiente HU: las reglas Strategy de ``reglas/`` deben invocar esta clase
al implementar tarifas reales. Hoy ninguna regla stub la usa (código listo,
aún no cableado).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.services.uvt_service import UvtService

_Q6 = Decimal("0.000001")


class CalculadorBaseRetencion:
    """
    Resuelve UVT y base mínima en pesos del año del documento.
    No decide si aplica retención; solo convierte/parametriza.
    """

    @staticmethod
    def valor_uvt(anio: int) -> Optional[Decimal]:
        return UvtService.obtener_valor_por_anio(anio)

    @staticmethod
    def base_minima_pesos(*, concepto: str, anio: int) -> Optional[Decimal]:
        """
        ``valor_base_uvt * UVT[anio]``.
        None si falta el concepto o la UVT del año (el llamador debe bloquear).
        Una sola lectura de concepto + UVT (sin N+1 vía ``row.base_minima_pesos``).
        """
        uvt = CalculadorBaseRetencion.valor_uvt(anio)
        if uvt is None:
            return None
        row = (
            ConceptoRetencion.objects.filter(concepto=concepto, anio=anio)
            .only("valor_base_uvt")
            .first()
        )
        if row is None:
            return None
        return (row.valor_base_uvt * uvt).quantize(_Q6, rounding=ROUND_HALF_UP)

    @staticmethod
    def supera_base_minima(
        base: Decimal, *, concepto: str, anio: int
    ) -> tuple[bool, Optional[Decimal], Optional[str]]:
        """
        Returns: (supera, base_minima_pesos, motivo_bloqueo).
        motivo_bloqueo no None → no se puede calcular (falta UVT/concepto).
        """
        uvt = CalculadorBaseRetencion.valor_uvt(anio)
        if uvt is None:
            return False, None, f"Sin UVT registrada para el año {anio}"
        row = (
            ConceptoRetencion.objects.filter(concepto=concepto, anio=anio)
            .only("valor_base_uvt")
            .first()
        )
        if row is None:
            return (
                False,
                None,
                f"Sin concepto de retención '{concepto}' para el año {anio}",
            )
        base_min = (row.valor_base_uvt * uvt).quantize(_Q6, rounding=ROUND_HALF_UP)
        return base >= base_min, base_min, None
