"""
Servicios para el modelo ProductoEtiqueta
"""

from typing import TYPE_CHECKING, Any, Dict, List

from django.db import transaction

from ewoa.inventory.errors.errores_producto_etiqueta import (
    ProductoEtiquetaCreateError,
    ProductoEtiquetaDeleteError,
    ProductoEtiquetaNotFoundError,
    ProductoEtiquetaUpdateError,
    ProductoEtiquetaValidationError,
)
from ewoa.inventory.models.productos import ProductoEtiqueta
from ewoa.inventory.selectors.producto_etiqueta_selectors import (
    ProductoEtiquetaSelector,
)
from ewoa.inventory.serializers.producto_etiqueta import ProductoEtiquetaSerializer
from ewoa.inventory.validators.producto_etiqueta_validator import (
    ProductoEtiquetaValidator,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class ProductoEtiquetaService:
    """Servicio para manejar la lógica de negocio de ProductoEtiqueta"""

    @staticmethod
    @transaction.atomic
    def create_etiqueta(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crear nueva etiqueta de producto"""
        try:
            ProductoEtiquetaValidator.validate_permissions(user, "create")

            data = serializer.initial_data
            ProductoEtiquetaValidator.validate_unique_etiqueta(data["etiqueta"])

            # Normalizar etiqueta a mayúsculas
            data["etiqueta"] = data["etiqueta"].strip().upper()

            serializer.is_valid(raise_exception=True)
            etiqueta = serializer.save()

            return {
                "message": "Etiqueta creada exitosamente",
                "data": {
                    "id": etiqueta.id,
                    "etiqueta": etiqueta.etiqueta,
                },
            }

        except Exception as e:
            raise ProductoEtiquetaCreateError(
                mensaje=f"Error al crear etiqueta: {str(e)}",
                solucion="Verifique los datos e intente nuevamente",
            )

    @staticmethod
    def get_etiqueta_by_id(user: "AbstractUser", etiqueta_id: int) -> Dict[str, Any]:
        """Obtener etiqueta por ID"""
        try:
            ProductoEtiquetaValidator.validate_permissions(user, "read")
            ProductoEtiquetaValidator.validate_etiqueta_exists(etiqueta_id)

            etiqueta = ProductoEtiqueta.objects.get(id=etiqueta_id)

            return {
                "message": "Etiqueta obtenida exitosamente",
                "data": {
                    "id": etiqueta.id,
                    "etiqueta": etiqueta.etiqueta,
                },
            }

        except Exception as e:
            raise ProductoEtiquetaValidationError(
                mensaje=f"Error al obtener etiqueta: {str(e)}",
                solucion="Verifique el ID de la etiqueta e intente nuevamente",
            )

    @staticmethod
    def get_etiquetas_list(user: "AbstractUser", search: str = None) -> Dict[str, Any]:
        """Obtener lista de etiquetas"""
        try:
            ProductoEtiquetaValidator.validate_permissions(user, "read")

            # Usar selector optimizado
            etiquetas = ProductoEtiquetaSelector.get_etiquetas_list_optimized(search)

            return {
                "message": "Etiquetas obtenidas exitosamente",
                "data": etiquetas,
                "count": len(etiquetas),
            }

        except Exception as e:
            raise ProductoEtiquetaValidationError(
                mensaje=f"Error al obtener etiquetas: {str(e)}",
                solucion="Intente nuevamente",
            )

    @staticmethod
    @transaction.atomic
    def update_etiqueta(
        user: "AbstractUser", etiqueta_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar etiqueta existente"""
        try:
            ProductoEtiquetaValidator.validate_permissions(user, "update")
            ProductoEtiquetaValidator.validate_etiqueta_exists(etiqueta_id)

            # Obtener la instancia existente
            etiqueta = ProductoEtiqueta.objects.get(id=etiqueta_id)

            data = serializer.initial_data
            ProductoEtiquetaValidator.validate_unique_etiqueta(
                data["etiqueta"], exclude_id=etiqueta_id
            )

            # Normalizar etiqueta a mayúsculas
            data["etiqueta"] = data["etiqueta"].strip().upper()

            # Crear un nuevo serializer con la instancia y los datos actualizados
            serializer = ProductoEtiquetaSerializer(instance=etiqueta, data=data)
            serializer.is_valid(raise_exception=True)
            etiqueta = serializer.save()

            return {
                "message": "Etiqueta actualizada exitosamente",
                "data": {
                    "id": etiqueta.id,
                    "etiqueta": etiqueta.etiqueta,
                },
            }

        except Exception as e:
            raise ProductoEtiquetaUpdateError(
                mensaje=f"Error al actualizar etiqueta: {str(e)}",
                solucion="Verifique los datos e intente nuevamente",
            )

    @staticmethod
    @transaction.atomic
    def delete_etiqueta(user: "AbstractUser", etiqueta_id: int) -> Dict[str, Any]:
        """Eliminar etiqueta"""
        try:
            ProductoEtiquetaValidator.validate_permissions(user, "delete")
            ProductoEtiquetaValidator.validate_etiqueta_exists(etiqueta_id)

            etiqueta = ProductoEtiqueta.objects.get(id=etiqueta_id)
            ProductoEtiquetaValidator.validate_not_in_use(etiqueta)

            etiqueta_nombre = etiqueta.etiqueta
            etiqueta.delete()

            return {
                "message": f"Etiqueta '{etiqueta_nombre}' eliminada exitosamente",
                "data": {"id": etiqueta_id, "etiqueta": etiqueta_nombre},
            }

        except Exception as e:
            raise ProductoEtiquetaDeleteError(
                mensaje=f"Error al eliminar etiqueta: {str(e)}",
                solucion="Verifique que la etiqueta no esté en uso e intente nuevamente",
            )

    @staticmethod
    def get_or_create_etiqueta(etiqueta_nombre: str) -> ProductoEtiqueta:
        """Obtener o crear etiqueta por nombre (método auxiliar)"""
        etiqueta_limpia = etiqueta_nombre.strip().upper()

        try:
            etiqueta, created = ProductoEtiqueta.objects.get_or_create(
                etiqueta=etiqueta_limpia
            )
            return etiqueta
        except Exception as e:
            raise ProductoEtiquetaCreateError(
                mensaje=f"Error al crear/obtener etiqueta '{etiqueta_limpia}': {str(e)}",
                solucion="Verifique el nombre de la etiqueta e intente nuevamente",
            )
