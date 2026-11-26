from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from django.db import transaction

from ewoa.agenda.models import AgendaServicioConfig
from ewoa.inventory.models.productos import Producto


class AgendaServicioConfigService:
    @classmethod
    def _sincronizar_productos_servicio(cls) -> None:
        """
        Materializa filas para productos ERP con tipo inventario servicio.
        """
        existentes = set(
            AgendaServicioConfig.objects.values_list("producto_id", flat=True)
        )
        faltantes = (
            Producto.objects.filter(
                activo=True,
                tipo_inventario__es_servicio=True,
                tipo_inventario__activo=True,
            )
            .exclude(id__in=existentes)
            .values_list("id", flat=True)
        )
        AgendaServicioConfig.objects.bulk_create(
            [AgendaServicioConfig(producto_id=pid) for pid in faltantes],
            ignore_conflicts=True,
        )

    @staticmethod
    def _qs_servicios():
        return (
            AgendaServicioConfig.objects.select_related("producto")
            .filter(
                producto__activo=True,
                producto__tipo_inventario__es_servicio=True,
                producto__tipo_inventario__activo=True,
            )
            .order_by("producto_id")
        )

    @staticmethod
    def _item(cfg: AgendaServicioConfig) -> Dict[str, Any]:
        producto = cfg.producto
        return {
            "producto_id": producto.id,
            "descripcion": producto.descripcion,
            "precio_unitario": str(producto.precio_venta_export or Decimal("0")),
            "duracion_minutos": cfg.duracion_minutos,
            "agendable": cfg.agendable,
        }

    @classmethod
    def listar(cls, *, solo_agendables: bool = False) -> List[Dict[str, Any]]:
        cls._sincronizar_productos_servicio()
        qs = cls._qs_servicios()
        if solo_agendables:
            qs = qs.filter(agendable=True, duracion_minutos__gt=0)
        return [cls._item(c) for c in qs]

    @classmethod
    @transaction.atomic
    def batch_update(cls, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        for row in items:
            producto_id = int(row["producto_id"])
            defaults = {
                "duracion_minutos": int(row.get("duracion_minutos", 30)),
                "agendable": bool(row.get("agendable", False)),
            }
            AgendaServicioConfig.objects.update_or_create(
                producto_id=producto_id,
                defaults=defaults,
            )
        return cls.listar()
