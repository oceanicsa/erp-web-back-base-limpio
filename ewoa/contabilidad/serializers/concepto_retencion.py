"""Serializers para ConceptoRetencion (solo lectura en tenant)."""

from __future__ import annotations

from decimal import Decimal
from typing import Mapping, Optional

from rest_framework import serializers

from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion


class ConceptoRetencionReadSerializer(serializers.ModelSerializer):
    """
    Lectura de concepto + UVT/base en pesos.

    Contrato de context:
    - ``uvt_por_anio``: ``dict[int, Decimal]`` año → valor UVT.
    - En listados (``many=True``) es **obligatorio** (evita N+1 vía
      ``ConceptoRetencion.valor_uvt_anio``). El service lo inyecta.
    - En detalle (instancia única) es opcional; si falta, el modelo
      consulta UVT por ``obj.anio``.
    """

    valor_base_uvt = serializers.DecimalField(
        max_digits=20,
        decimal_places=6,
        coerce_to_string=True,
    )
    pct_declarante = serializers.DecimalField(
        max_digits=8,
        decimal_places=4,
        coerce_to_string=True,
    )
    pct_no_declarante = serializers.DecimalField(
        max_digits=8,
        decimal_places=4,
        coerce_to_string=True,
    )
    valor_uvt = serializers.SerializerMethodField()
    base_minima_pesos = serializers.SerializerMethodField()

    class Meta:
        model = ConceptoRetencion
        fields = (
            "id",
            "uuid",
            "concepto",
            "anio",
            "valor_base_uvt",
            "pct_declarante",
            "pct_no_declarante",
            "valor_uvt",
            "base_minima_pesos",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def _uvt_map(self) -> Optional[Mapping[int, Decimal]]:
        uvt_map = self.context.get("uvt_por_anio")
        # parent != None ⇒ estamos dentro de ListSerializer (many=True).
        if self.parent is not None and uvt_map is None:
            raise ValueError(
                "ConceptoRetencionReadSerializer(many=True) requiere "
                "context['uvt_por_anio'] para evitar N+1 en UVT."
            )
        return uvt_map

    def get_valor_uvt(self, obj: ConceptoRetencion) -> Optional[str]:
        valor = obj.valor_uvt_anio(uvt_por_anio=self._uvt_map())
        return str(valor) if valor is not None else None

    def get_base_minima_pesos(self, obj: ConceptoRetencion) -> Optional[str]:
        base = obj.base_minima_pesos(uvt_por_anio=self._uvt_map())
        return str(base) if base is not None else None
