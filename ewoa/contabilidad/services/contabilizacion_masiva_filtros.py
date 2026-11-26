"""
Filtros opcionales — contabilización masiva (inventario y orígenes con fecha/bodega).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from django.db.models import Exists, OuterRef, QuerySet

from ewoa.inventory.models.documentos import DocumentoItem


@dataclass(frozen=True)
class FiltrosContabilizacionMasiva:
    fecha_desde: date | None = None
    fecha_hasta: date | None = None
    bodega_id: int | None = None
    tipo_documento_id: int | None = None
    numero_documento_desde: int | None = None
    numero_documento_hasta: int | None = None

    @classmethod
    def vacio(cls) -> FiltrosContabilizacionMasiva:
        return cls()

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> FiltrosContabilizacionMasiva:
        if not data:
            return cls.vacio()
        return cls(
            fecha_desde=data.get("fecha_desde"),
            fecha_hasta=data.get("fecha_hasta"),
            bodega_id=data.get("bodega_id"),
            tipo_documento_id=data.get("tipo_documento_id"),
            numero_documento_desde=data.get("numero_documento_desde"),
            numero_documento_hasta=data.get("numero_documento_hasta"),
        )

    def restringe_solo_inventario(self) -> bool:
        return (
            self.tipo_documento_id is not None
            or self.numero_documento_desde is not None
            or self.numero_documento_hasta is not None
        )

    def aplica_filtros_inventario(self, qs: QuerySet) -> QuerySet:
        if self.fecha_desde:
            qs = qs.filter(fecha__gte=self.fecha_desde)
        if self.fecha_hasta:
            qs = qs.filter(fecha__lte=self.fecha_hasta)
        if self.tipo_documento_id:
            qs = qs.filter(tipo_de_documento_id=self.tipo_documento_id)
        if self.numero_documento_desde is not None:
            qs = qs.filter(numero_documento__gte=self.numero_documento_desde)
        if self.numero_documento_hasta is not None:
            qs = qs.filter(numero_documento__lte=self.numero_documento_hasta)
        if self.bodega_id:
            qs = qs.filter(
                Exists(
                    DocumentoItem.objects.filter(
                        documento_id=OuterRef("pk"),
                        bodega_id=self.bodega_id,
                    )
                )
            )
        return qs

    def aplica_filtros_registro_simple(
        self,
        qs: QuerySet,
        *,
        campo_fecha: str = "fecha",
        campo_bodega: str = "bodega_id",
    ) -> QuerySet:
        if self.restringe_solo_inventario():
            return qs.none()
        if self.fecha_desde:
            qs = qs.filter(**{f"{campo_fecha}__gte": self.fecha_desde})
        if self.fecha_hasta:
            qs = qs.filter(**{f"{campo_fecha}__lte": self.fecha_hasta})
        if self.bodega_id:
            qs = qs.filter(**{campo_bodega: self.bodega_id})
        return qs
