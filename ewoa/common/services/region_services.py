"""Servicios para Region (Región)."""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_region import (
    RegionCreateError,
    RegionDeleteError,
    RegionDuplicateError,
    RegionInUseError,
    RegionNotFoundError,
    RegionPaisNotFoundError,
    RegionPermissionError,
    RegionRequiredFieldError,
    RegionUpdateError,
    RegionValidationError,
)
from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.common.serializers.pais import RegionSerializer
from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class RegionService:
    """Servicio para manejar la lógica de negocio de Region (Región)."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise RegionPermissionError()

        permission_map = {
            "create": "common.add_region",
            "read": "common.view_region",
            "update": "common.change_region",
            "delete": "common.delete_region",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise RegionPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos."""
        required_fields = ["pais", "descripcion"]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise RegionRequiredFieldError(field)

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
    def validate_pais_exists(pais: int) -> None:
        """Validar que el país existe."""
        if not Pais.objects.filter(id=pais).exists():
            raise RegionPaisNotFoundError()

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar unicidad de descripción."""
        if not descripcion:
            return

        queryset = Region.objects.filter(descripcion=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise RegionDuplicateError("descripcion")

    @staticmethod
    def create_Region(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nueva región."""
        try:
            RegionService.validate_permissions(user, "create")

            RegionService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            # Validar que el país existe
            pais = data.get("pais")
            if pais:
                try:
                    pais_int = int(pais)
                    RegionService.validate_pais_exists(pais_int)
                except (ValueError, TypeError):
                    raise RegionRequiredFieldError("pais")

            truncated_descripcion = RegionService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            RegionService.validate_unique_description(data.get("descripcion"))

            if not serializer.is_valid():
                raise RegionValidationError(serializer.errors)

            with transaction.atomic():
                region_obj = serializer.save()

                response_serializer = RegionSerializer(region_obj)
                response_data = response_serializer.data

                return {
                    "message": "Región creada exitosamente",
                    "data": response_data,
                }

        except (
            RegionPermissionError,
            RegionRequiredFieldError,
            RegionValidationError,
            RegionDuplicateError,
            RegionPaisNotFoundError,
        ):
            raise
        except Exception as e:
            raise RegionCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_Region_exists(region: int) -> None:
        """Validar que la Region existe."""
        if not Region.objects.filter(id=region).exists():
            raise RegionNotFoundError()

    @staticmethod
    def update_Region(
        user: "AbstractUser", region: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar Region existente."""
        try:
            RegionService.validate_permissions(user, "update")
            RegionService.validate_Region_exists(region)

            RegionService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            # Validar que el país existe
            pais = data.get("pais")
            if pais:
                try:
                    pais_int = int(pais)
                    RegionService.validate_pais_exists(pais_int)
                except (ValueError, TypeError):
                    raise RegionRequiredFieldError("pais")

            truncated_descripcion = RegionService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            RegionService.validate_unique_description(
                data.get("descripcion"), exclude_id=region
            )

            if not serializer.is_valid():
                raise RegionValidationError(serializer.errors)

            with transaction.atomic():
                region_obj = serializer.save()

                response_serializer = RegionSerializer(region_obj)
                response_data = response_serializer.data

                return {
                    "message": "Región modificada exitosamente",
                    "data": response_data,
                }

        except (
            RegionPermissionError,
            RegionNotFoundError,
            RegionRequiredFieldError,
            RegionValidationError,
            RegionDuplicateError,
            RegionPaisNotFoundError,
        ):
            raise
        except Exception as e:
            raise RegionUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_Region_not_in_use(region: int) -> None:
        """Validar que la Region no esté siendo usada."""

        # Verificar si la Region está asociada a ciudades
        if Ciudad.objects.filter(region=region).exists():
            raise RegionInUseError()

    @staticmethod
    def delete_Region(user: "AbstractUser", region: int) -> Dict[str, Any]:
        """Eliminar Region."""
        try:
            RegionService.validate_permissions(user, "delete")
            RegionService.validate_Region_exists(region)
            RegionService.validate_Region_not_in_use(region)

            # Obtener la Region antes de eliminarla (para logs)
            region_obj = Region.objects.get(id=region)

            with transaction.atomic():
                region_obj.delete()

                return {
                    "message": "Región eliminada exitosamente",
                    "data": {
                        "id": region,
                    },
                }

        except (
            RegionPermissionError,
            RegionNotFoundError,
            RegionInUseError,
        ):
            raise
        except Exception as e:
            raise RegionDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_Region_by_id(user: "AbstractUser", region: int) -> Dict[str, Any]:
        """Obtener Region por ID."""
        try:
            RegionService.validate_permissions(user, "read")
            RegionService.validate_Region_exists(region)

            # Obtener la Region
            region_obj = Region.objects.get(id=region)

            response_serializer = RegionSerializer(region_obj)
            response_data = response_serializer.data

            return {
                "message": "Información de región",
                "data": response_data,
            }

        except (
            RegionPermissionError,
            RegionNotFoundError,
        ):
            raise
        except Exception as e:
            raise e

    @staticmethod
    def delete_all(request):
        """Eliminar todos las regiones usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Region,
                user=request.user,
                permission_name="common.delete_region",
                model_name_plural="regiones",
                request=request,
            )

            return result

        except Exception as e:
            raise RegionDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya regiones en uso e intente nuevamente",
            )
