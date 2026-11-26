"""
Validador para ProductoEtiqueta
"""

from typing import TYPE_CHECKING, Any, Dict

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.inventory.errors.errores_producto_etiqueta import (
    ProductoEtiquetaAlreadyExistsError,
    ProductoEtiquetaPermissionError,
    ProductoEtiquetaRequiredFieldError,
    ProductoEtiquetaValidationError,
)
from ewoa.inventory.models.productos import ProductoEtiqueta

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class ProductoEtiquetaValidator:
    """Validador para reglas de negocio de ProductoEtiqueta"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """
        Validar permisos del usuario para la acción especificada

        Args:
            user: Usuario autenticado
            action: Acción a realizar (create, read, update, delete)

        Raises:
            ProductoEtiquetaPermissionError: Si el usuario no tiene permisos
        """
        if not user.is_authenticated:
            raise ProductoEtiquetaPermissionError()

        permission_map = {
            "create": "inventory.add_productoetiqueta",
            "read": "inventory.view_productoetiqueta",
            "update": "inventory.change_productoetiqueta",
            "delete": "inventory.delete_productoetiqueta",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if not user.has_perm(permission):
            raise ProductoEtiquetaPermissionError()

    @staticmethod
    def validate_unique_etiqueta(etiqueta: str, exclude_id: int = None) -> None:
        """
        Validar que la etiqueta sea única

        Args:
            etiqueta: Nombre de la etiqueta
            exclude_id: ID a excluir de la validación (para updates)

        Raises:
            ProductoEtiquetaAlreadyExistsError: Si la etiqueta ya existe
        """
        queryset = ProductoEtiqueta.objects.filter(etiqueta__iexact=etiqueta)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise ProductoEtiquetaAlreadyExistsError(etiqueta)

    @staticmethod
    def validate_etiqueta_exists(etiqueta_id: int) -> None:
        """
        Validar que la etiqueta existe

        Args:
            etiqueta_id: ID de la etiqueta

        Raises:
            ProductoEtiquetaNotFoundError: Si la etiqueta no existe
        """
        from ewoa.inventory.errors.errores_producto_etiqueta import (
            ProductoEtiquetaNotFoundError,
        )

        if not ProductoEtiqueta.objects.filter(id=etiqueta_id).exists():
            raise ProductoEtiquetaNotFoundError(etiqueta_id)

    @staticmethod
    def validate_not_in_use(etiqueta: ProductoEtiqueta) -> None:
        """
        Validar que la etiqueta no esté en uso

        Args:
            etiqueta: Instancia de ProductoEtiqueta

        Raises:
            ProductoEtiquetaInUseError: Si la etiqueta está en uso
        """
        from ewoa.inventory.errors.errores_producto_etiqueta import (
            ProductoEtiquetaInUseError,
        )
        from ewoa.inventory.models.productos import Producto

        if Producto.objects.filter(etiquetas=etiqueta).exists():
            raise ProductoEtiquetaInUseError()
