"""Catálogo de widgets parametrizables del dashboard principal (por empresa / tenant).

Solo se persisten en BD las excepciones con ``visualizar=False``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class DashboardWidgetDef:
    codigo: str
    nombre: str
    descripcion: str
    orden: int


class DashboardWidgetCodigo:
    VALOR_STOCK = "valor_stock"


DASHBOARD_WIDGETS_CATALOGO: Tuple[DashboardWidgetDef, ...] = (
    DashboardWidgetDef(
        codigo=DashboardWidgetCodigo.VALOR_STOCK,
        nombre="Valor stock",
        descripcion="Costo total, venta potencial y margen del inventario.",
        orden=1,
    ),
)

DASHBOARD_WIDGETS_CODIGOS: Tuple[str, ...] = tuple(
    w.codigo for w in DASHBOARD_WIDGETS_CATALOGO
)


def mapa_visibilidad_por_defecto() -> Dict[str, bool]:
    """
    Sin filas en BD: todos los widgets visibles.
    """
    return dict.fromkeys(DASHBOARD_WIDGETS_CODIGOS, True)
