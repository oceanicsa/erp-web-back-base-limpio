"""
Columnas de la plantilla Excel — saldos iniciales inventario.
"""

from decimal import Decimal
from typing import Any, Dict, List

from django.db.models import QuerySet

from ewoa.core.models.mixins import CampoDescripcionTipoImportar
from ewoa.inventory.models.productos import Producto


def obtener_campos_plantilla_saldos_inventario() -> List[CampoDescripcionTipoImportar]:
    return [
        CampoDescripcionTipoImportar(llave="referencia", titulo="Referencia", tipo=str),
        CampoDescripcionTipoImportar(
            llave="descripcion",
            titulo="Descripción",
            tipo=str,
            obligatorio=True,
        ),
        CampoDescripcionTipoImportar(llave="unidad", titulo="Unidad", tipo=str),
        CampoDescripcionTipoImportar(llave="cantidad", titulo="Cantidad", tipo=Decimal),
        CampoDescripcionTipoImportar(
            llave="costo_unitario",
            titulo="Costo unitario",
            tipo=Decimal,
        ),
    ]


def filas_plantilla_desde_productos(qs: QuerySet[Producto]) -> List[Dict[str, Any]]:
    filas: List[Dict[str, Any]] = []
    for producto in qs.order_by("descripcion"):
        unidad = ""
        if producto.unidad_medida_id:
            unidad = producto.unidad_medida.descripcion or ""
        filas.append(
            {
                "referencia": producto.referencia or "",
                "descripcion": producto.descripcion,
                "unidad": unidad,
                "cantidad": "",
                "costo_unitario": "",
            }
        )
    return filas
