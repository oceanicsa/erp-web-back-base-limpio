"""Costo último de kits derivado de sus componentes (no editable manualmente)."""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from django.db import transaction

from ewoa.inventory.models.productos import KitComponente, Producto

_COSTO_QUANTIZE = Decimal("0.0001")


class KitCostoService:
    """Calcula y persiste el costo último de productos marcados como kit."""

    @staticmethod
    def calcular_costo_ultimo_kit(producto_kit: Producto) -> Decimal:
        """
        Suma costo_ultimo × cantidad de cada componente activo.
        Regla Excel: el kit refleja el costo de insumos (ej. bolsa 120g × 150 = 18.000).
        """
        if not producto_kit.es_kit:
            return Decimal(str(producto_kit.costo_ultimo or 0)).quantize(_COSTO_QUANTIZE)

        total = Decimal("0")
        componentes = KitComponente.objects.filter(
            producto_kit_id=producto_kit.id, activo=True
        ).select_related("producto_componente")

        for componente in componentes:
            unitario = Decimal(str(componente.producto_componente.costo_ultimo or 0))
            cantidad = Decimal(str(componente.cantidad))
            total += unitario * cantidad

        total += Decimal(str(producto_kit.costo_adicional or 0))

        return total.quantize(_COSTO_QUANTIZE)

    @staticmethod
    @transaction.atomic
    def sincronizar_costo_ultimo_kit(producto_kit_id: int) -> Decimal:
        producto_kit = Producto.objects.get(id=producto_kit_id)
        if not producto_kit.es_kit:
            return Decimal(str(producto_kit.costo_ultimo or 0)).quantize(_COSTO_QUANTIZE)

        nuevo = KitCostoService.calcular_costo_ultimo_kit(producto_kit)
        if producto_kit.costo_ultimo != nuevo:
            producto_kit.costo_ultimo = nuevo
            producto_kit.save(update_fields=["costo_ultimo"])
        return nuevo

    @staticmethod
    def propagar_costo_a_kits_padre(producto_componente_id: int) -> list[int]:
        """Recalcula kits que usan este producto como componente."""
        kit_ids: Iterable[int] = (
            KitComponente.objects.filter(producto_componente_id=producto_componente_id)
            .values_list("producto_kit_id", flat=True)
            .distinct()
        )
        actualizados: list[int] = []
        for kit_id in kit_ids:
            KitCostoService.sincronizar_costo_ultimo_kit(kit_id)
            actualizados.append(kit_id)
        return actualizados

    @staticmethod
    def costo_ultimo_enviado_es_editable(
        producto: Producto, costo_ultimo_enviado
    ) -> bool:
        """Kits: el costo último solo puede coincidir con el calculado (o omitirse)."""
        if not producto.es_kit or costo_ultimo_enviado is None:
            return True
        try:
            enviado = Decimal(str(costo_ultimo_enviado)).quantize(_COSTO_QUANTIZE)
        except (ArithmeticError, ValueError, TypeError):
            return True
        calculado = KitCostoService.calcular_costo_ultimo_kit(producto)
        return enviado == calculado
