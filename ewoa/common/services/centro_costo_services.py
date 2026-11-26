"""Servicios para CentroDeCosto."""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_centro_costo import (
    CentroCostoCreateError,
    CentroCostoDeleteError,
    CentroCostoDuplicateError,
    CentroCostoInUseError,
    CentroCostoNotFoundError,
    CentroCostoPermissionError,
    CentroCostoRequiredFieldError,
    CentroCostoUpdateError,
    CentroCostoValidationError,
)
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.common.serializers.centro_costo import CentroDeCostoSerializer
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import DocumentoItem

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class CentroCostoService:
    """Servicio para manejar la lógica de negocio de CentroDeCosto."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise CentroCostoPermissionError()

        permission_map = {
            "create": "common.add_centrodecosto",
            "read": "common.view_centrodecosto",
            "update": "common.change_centrodecosto",
            "delete": "common.delete_centrodecosto",
        }

        permission = permission_map.get(action)
        if not permission:
            raise CentroCostoValidationError(
                {
                    "general": [
                        {
                            "code": "CENCOS_005",
                            "message": f"La acción '{action}' no es válida.",
                            "solution": "Contacte al administrador del sistema",
                        }
                    ]
                }
            )

        if permission and not user.has_perm(permission):
            raise CentroCostoPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos."""
        required_fields = ["descripcion"]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise CentroCostoRequiredFieldError(field)

    @staticmethod
    def validate_descripcion_length(data: Dict[str, Any]) -> str | None:
        """
        Validar longitud de la descripción (máximo 250 caracteres).
        Retorna la descripción truncada si es necesario, o None si no hay cambios.
        """
        descripcion = data.get("descripcion")
        if descripcion and len(descripcion) > 250:
            return descripcion[:250]
        return None

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar unicidad de descripción."""
        if not descripcion:
            return

        queryset = CentroDeCosto.objects.filter(descripcion=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise CentroCostoDuplicateError("descripcion")

    @staticmethod
    def create_centro_costo(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nuevo centro de costo."""
        try:
            CentroCostoService.validate_permissions(user, "create")

            CentroCostoService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            truncated_descripcion = CentroCostoService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            CentroCostoService.validate_unique_description(data.get("descripcion"))

            if not serializer.is_valid():
                raise CentroCostoValidationError(serializer.errors)

            with transaction.atomic():
                centro_costo = serializer.save()

                response_serializer = CentroDeCostoSerializer(centro_costo)
                response_data = response_serializer.data

                return {
                    "message": "Centro de costo creado exitosamente",
                    "data": response_data,
                }

        except (
            CentroCostoPermissionError,
            CentroCostoRequiredFieldError,
            CentroCostoValidationError,
            CentroCostoDuplicateError,
        ):
            raise
        except Exception as e:
            raise CentroCostoCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_centro_exists(centro_id: int) -> None:
        """Validar que el centro de costo existe."""
        if not CentroDeCosto.objects.filter(id=centro_id).exists():
            raise CentroCostoNotFoundError()

    @staticmethod
    def update_centro_costo(
        user: "AbstractUser", centro_id: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar centro de costo existente."""
        try:
            CentroCostoService.validate_permissions(user, "update")
            CentroCostoService.validate_centro_exists(centro_id)

            CentroCostoService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            truncated_descripcion = CentroCostoService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            CentroCostoService.validate_unique_description(
                data.get("descripcion"), exclude_id=centro_id
            )

            if not serializer.is_valid():
                raise CentroCostoValidationError(serializer.errors)

            with transaction.atomic():
                centro_costo = serializer.save()

                response_serializer = CentroDeCostoSerializer(centro_costo)
                response_data = response_serializer.data

                return {
                    "message": "Centro de costo modificado exitosamente",
                    "data": response_data,
                }

        except (
            CentroCostoPermissionError,
            CentroCostoNotFoundError,
            CentroCostoRequiredFieldError,
            CentroCostoValidationError,
            CentroCostoDuplicateError,
        ):
            raise
        except Exception as e:
            raise CentroCostoUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_centro_not_in_use(centro_id: int) -> None:
        """Validar que el centro de costo no esté siendo usado."""

        # Verificar si el centro de costo está asociado a terceros
        if Tercero.objects.filter(centro_costo=centro_id).exists():
            raise CentroCostoInUseError()

        # Verificar si el centro de costo está asociado a bodegas
        if Bodega.objects.filter(centro_costo=centro_id).exists():
            raise CentroCostoInUseError()

        # Verificar si el centro de costo está asociado a items de documentos
        if DocumentoItem.objects.filter(centro_costo=centro_id).exists():
            raise CentroCostoInUseError()

    @staticmethod
    def delete_centro_costo(user: "AbstractUser", centro_id: int) -> Dict[str, Any]:
        """Eliminar centro de costo."""
        try:
            CentroCostoService.validate_permissions(user, "delete")
            CentroCostoService.validate_centro_exists(centro_id)
            CentroCostoService.validate_centro_not_in_use(centro_id)

            centro_costo = CentroDeCosto.objects.get(id=centro_id)

            with transaction.atomic():
                centro_costo.delete()

                return {
                    "message": "Centro de costo eliminado exitosamente",
                    "data": {
                        "id": centro_id,
                    },
                }

        except (
            CentroCostoPermissionError,
            CentroCostoNotFoundError,
            CentroCostoInUseError,
        ):
            raise
        except Exception as e:
            raise CentroCostoDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_centro_costo_by_id(user: "AbstractUser", centro_id: int) -> Dict[str, Any]:
        """Obtener centro de costo por ID."""
        try:
            CentroCostoService.validate_permissions(user, "read")
            CentroCostoService.validate_centro_exists(centro_id)

            centro_costo = CentroDeCosto.objects.get(id=centro_id)

            response_serializer = CentroDeCostoSerializer(centro_costo)
            response_data = response_serializer.data

            return {
                "message": "Información de centro de costo",
                "data": response_data,
            }

        except (CentroCostoPermissionError, CentroCostoNotFoundError):
            raise
        except Exception as e:
            raise e

    @staticmethod
    def delete_all(request):
        """Eliminar todos las centros de costo usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=CentroDeCosto,
                user=request.user,
                permission_name="common.delete_centrodecosto",
                model_name_plural="centros de costo",
                request=request,
            )

            return result

        except Exception as e:
            raise CentroCostoDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya centros de costo en uso e intente nuevamente",
            )
