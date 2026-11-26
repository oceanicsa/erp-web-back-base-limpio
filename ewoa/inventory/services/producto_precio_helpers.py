"""
Servicios auxiliares para el manejo de precios de productos (usados por ProductoService)
"""

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from ewoa.inventory.errors.errores_producto import (
    ProductoCreateError,
    ProductoPrecioValidationError,
    ProductoUpdateError,
)
from ewoa.inventory.models.productos import PrecioEtiqueta, Producto, ProductoPrecio

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

PERMISSION_VIEW_PRODUCTO_PRECIOS = "inventory.view_producto_precios"


class ProductoPrecioHelpers:
    """Servicio auxiliar para manejo de precios de productos"""

    @staticmethod
    def user_can_view_precios(user: Optional["AbstractUser"]) -> bool:
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if getattr(user, "is_superuser", False):
            return True
        return user.has_perm(PERMISSION_VIEW_PRODUCTO_PRECIOS)

    @staticmethod
    def sanitize_precios_data_for_user(
        user: Optional["AbstractUser"],
        precios_data: Optional[List[Dict[str, Any]]],
    ) -> Optional[List[Dict[str, Any]]]:
        if ProductoPrecioHelpers.user_can_view_precios(user):
            return precios_data
        return None

    @staticmethod
    def validate_precios(precios_data: List[Dict[str, Any]]) -> None:
        """Validar precios si están presentes"""
        if not precios_data:
            return

        if not isinstance(precios_data, list):
            raise ProductoPrecioValidationError(
                mensaje="Los precios deben ser una lista",
                solucion="Proporcione un array de precios válido",
            )

        for i, precio in enumerate(precios_data):
            if not isinstance(precio, dict):
                raise ProductoPrecioValidationError(
                    mensaje=f"El precio en posición {i} debe ser un objeto",
                    solucion="Cada precio debe ser un objeto con campos 'numero_precio' y 'precio'",
                )

            if "numero_precio" not in precio or precio["numero_precio"] is None:
                raise ProductoPrecioValidationError(
                    mensaje=f"El campo 'numero_precio' es requerido en el precio {i}",
                    solucion="Proporcione un número de precio válido",
                )

            if "precio" not in precio or precio["precio"] is None:
                raise ProductoPrecioValidationError(
                    mensaje=f"El campo 'precio' es requerido en el precio {i}",
                    solucion="Proporcione un valor de precio válido",
                )

            try:
                numero = int(precio["numero_precio"])
            except (TypeError, ValueError) as exc:
                raise ProductoPrecioValidationError(
                    mensaje=(
                        f"El número de precio en la posición {i} "
                        "debe ser numérico."
                    ),
                    solucion="Proporcione un número de precio entero válido",
                ) from exc

            try:
                valor_precio = Decimal(str(precio["precio"]).strip())
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ProductoPrecioValidationError(
                    mensaje=f"El precio en la posición {i} debe ser numérico.",
                    solucion="Proporcione un valor de precio válido",
                ) from exc

            if numero <= 0:
                raise ProductoPrecioValidationError(
                    mensaje=f"El número de precio debe ser mayor a cero en el precio {i}",
                    solucion="Proporcione un número de precio válido mayor a cero",
                )

            if valor_precio < Decimal("0"):
                raise ProductoPrecioValidationError(
                    mensaje=f"El precio debe ser mayor a cero en el precio {i}",
                    solucion="Proporcione un valor de precio válido mayor a cero",
                )

    @staticmethod
    def create_precios(producto: Producto, precios_data: List[Dict[str, Any]]) -> None:
        """Crear precios relacionados al producto"""
        if not precios_data:
            return

        try:
            for precio_data in precios_data:
                ProductoPrecio.objects.create(
                    producto=producto,
                    numero_precio=precio_data["numero_precio"],
                    precio=precio_data["precio"],
                )
        except Exception as e:
            raise ProductoCreateError(
                mensaje=f"Error al crear precios: {str(e)}",
                solucion="Verificar los datos de precios e intente nuevamente",
            )

    @staticmethod
    def update_precios(producto: Producto, precios_data: List[Dict[str, Any]]) -> None:
        """Actualizar precios relacionados al producto"""
        if precios_data is None:  # Si no se envían precios, no hacer nada
            return

        try:
            # Eliminar precios existentes
            ProductoPrecio.objects.filter(producto=producto).delete()

            # Crear nuevos precios
            if precios_data:  # Solo crear si hay precios
                ProductoPrecioHelpers.create_precios(producto, precios_data)
        except Exception as e:
            raise ProductoUpdateError(
                mensaje=f"Error al actualizar precios: {str(e)}",
                solucion="Verificar los datos de precios e intente nuevamente",
            )

    @staticmethod
    def get_precios(
        producto: Producto,
        etiquetas_map: Optional[Dict[int, str]] = None,
    ) -> List[Dict[str, Any]]:
        """Obtener precios del producto (usa prefetch si está disponible)."""
        prefetched = getattr(producto, "_prefetched_objects_cache", None)
        if prefetched is not None and "producto_precio" in prefetched:
            precios = sorted(
                list(producto.producto_precio.all()),
                key=lambda p: p.numero_precio,
            )
        else:
            precios = list(
                ProductoPrecio.objects.filter(producto=producto).order_by(
                    "numero_precio"
                )
            )
        if not precios:
            return []

        if etiquetas_map is None:
            etiquetas_map = {
                e.numero_precio: e.etiqueta
                for e in PrecioEtiqueta.objects.filter(
                    numero_precio__in=[p.numero_precio for p in precios]
                )
            }

        return [
            {
                "numero_precio": p.numero_precio,
                "precio": str(p.precio),
                "etiqueta": etiquetas_map.get(p.numero_precio, ""),
            }
            for p in precios
        ]

    @staticmethod
    def prepare_response_with_precios(
        producto: Producto,
        precios_data: List[Dict[str, Any]] = None,
        user: Optional["AbstractUser"] = None,
    ) -> Dict[str, Any]:
        from ewoa.inventory.serializers.productos import ProductoSerializer

        serializer = ProductoSerializer(producto)
        response_data = serializer.data

        if not ProductoPrecioHelpers.user_can_view_precios(user):
            response_data["precios"] = []
        elif precios_data is not None:
            response_data["precios"] = precios_data
        else:
            response_data["precios"] = ProductoPrecioHelpers.get_precios(producto)

        return response_data
