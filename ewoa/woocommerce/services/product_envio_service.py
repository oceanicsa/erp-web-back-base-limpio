"""Marca productos para e-commerce y dispara sincronización solo sobre la selección."""

from __future__ import annotations

from typing import Any, Dict, List

from ewoa.inventory.models.grupo import EcommerceMostrarChoices
from ewoa.inventory.models.productos import Producto
from ewoa.woocommerce.services.product_sync_service import ProductSyncService


class ProductEnvioService:
    """Prepara visibilidad e-commerce y sincroniza productos elegidos en el panel."""

    @classmethod
    def listar_marcados(cls) -> List[Dict[str, Any]]:
        """Productos activos con visibilidad e-commerce (publicar o borrador)."""
        return list(
            Producto.objects.filter(
                activo=True,
                ecommerce_mostrar__in=(
                    EcommerceMostrarChoices.PUBLICAR,
                    EcommerceMostrarChoices.BORRADOR,
                ),
            )
            .order_by("codigo")
            .values("id", "codigo", "descripcion", "referencia", "ecommerce_mostrar")
        )

    @classmethod
    def sincronizar_seleccionados(
        cls,
        items: List[Dict[str, Any]],
        *,
        usuario_username: str | None = None,
    ) -> Dict[str, Any]:
        if not items:
            return ProductSyncService()._empty_response()

        producto_ids: List[int] = []
        for raw in items:
            producto_id = int(raw["id"])
            ecommerce_mostrar = int(raw["ecommerce_mostrar"])
            if ecommerce_mostrar not in (
                EcommerceMostrarChoices.PUBLICAR,
                EcommerceMostrarChoices.BORRADOR,
            ):
                raise ValueError(
                    "ecommerce_mostrar debe ser 1 (publicar) o 2 (borrador) por producto."
                )
            updated = Producto.objects.filter(
                pk=producto_id,
                activo=True,
            ).update(ecommerce_mostrar=ecommerce_mostrar)
            if not updated:
                raise ValueError(f"Producto id={producto_id} no encontrado o inactivo.")
            producto_ids.append(producto_id)

        return ProductSyncService().sincronizar(
            filtros={"producto_ids": producto_ids},
            usuario_username=usuario_username,
        )
