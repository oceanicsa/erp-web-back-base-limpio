"""
Saldos de producto para el listado de ProductosView (bodega del usuario y desglose admin).

Usa la misma lógica de cálculo que el informe de Saldos Detallado a la fecha actual
(incluye movimientos intramensuales, no solo el cierre mensual en SaldoProducto).
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from typing import Any

from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.services.saldos_detallado_service import SaldosDetalladoService

_METODO_VALORIZACION_LISTADO = "costo_ultimo"


class ProductoSaldoListadoService:
    @classmethod
    def _calcular_saldo(cls, producto_id: int, bodega_id: int) -> float:
        fecha_corte = date.today()
        es_ultimo_dia = (
            fecha_corte.day == monthrange(fecha_corte.year, fecha_corte.month)[1]
        )
        saldo_data = SaldosDetalladoService._calcular_saldo_a_fecha(
            producto_id,
            bodega_id,
            fecha_corte,
            es_ultimo_dia,
            _METODO_VALORIZACION_LISTADO,
        )
        return float(saldo_data.get("saldo") or 0)

    @classmethod
    def enriquecer_resultados(cls, user, resultados: list[dict[str, Any]]) -> None:
        if not resultados:
            return

        maneja_map: dict[int, bool] = {}
        producto_ids: list[int] = []
        for row in resultados:
            pid = row.get("id")
            if pid is None:
                continue
            maneja = bool(row.get("maneja_existencias", True))
            maneja_map[int(pid)] = maneja
            if maneja:
                producto_ids.append(int(pid))

        bodega_usuario_id = getattr(user, "bodega_id", None)

        for row in resultados:
            row["saldo_bodega_usuario"] = None
            row["saldos_por_bodega"] = []

        if not producto_ids:
            return

        # Todas las bodegas activas para el tooltip de saldos (visible para cualquier
        # usuario con acceso al listado de productos, no solo administradores).
        bodegas_activas: list[dict[str, Any]] = list(
            Bodega.objects.filter(activo=True)
            .order_by("prefijo", "descripcion")
            .values("id", "descripcion", "prefijo")
        )

        for row in resultados:
            pid = row.get("id")
            if pid is None or not maneja_map.get(int(pid)):
                continue

            producto_id = int(pid)

            if bodega_usuario_id:
                row["saldo_bodega_usuario"] = cls._calcular_saldo(
                    producto_id, int(bodega_usuario_id)
                )
            else:
                row["saldo_bodega_usuario"] = 0.0

            if bodegas_activas:
                row["saldos_por_bodega"] = [
                    {
                        "bodega_id": bodega["id"],
                        "bodega_descripcion": (
                            bodega["descripcion"] or bodega["prefijo"] or ""
                        ),
                        "saldo": cls._calcular_saldo(producto_id, int(bodega["id"])),
                    }
                    for bodega in bodegas_activas
                ]
