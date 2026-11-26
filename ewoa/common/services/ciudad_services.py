"""Servicios para Ciudad."""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_ciudad import (
    CiudadCreateError,
    CiudadDeleteError,
    CiudadDuplicateError,
    CiudadInUseError,
    CiudadNotFoundError,
    CiudadPermissionError,
    CiudadRegionNotFoundError,
    CiudadRequiredFieldError,
    CiudadUpdateError,
    CiudadValidationError,
)
from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.models.pais import Ciudad, Region
from ewoa.common.models.tercero import Tercero
from ewoa.common.serializers.pais import CiudadSerializer
from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class CiudadService:
    """Servicio para manejar la lógica de negocio de Ciudad."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise CiudadPermissionError()

        permission_map = {
            "create": "common.add_ciudad",
            "read": "common.view_ciudad",
            "update": "common.change_ciudad",
            "delete": "common.delete_ciudad",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise CiudadPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos."""
        required_fields = ["region", "descripcion"]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise CiudadRequiredFieldError(field)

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
    def validate_region_exists(region: int) -> None:
        """Validar que la región existe."""
        if not Region.objects.filter(id=region).exists():
            raise CiudadRegionNotFoundError()

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar unicidad de descripción."""
        if not descripcion:
            return

        queryset = Ciudad.objects.filter(descripcion=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise CiudadDuplicateError("descripcion")

    @staticmethod
    def create_ciudad(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nueva ciudad."""
        try:
            CiudadService.validate_permissions(user, "create")

            CiudadService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            # Validar que la región existe
            region = data.get("region")
            if region:
                try:
                    region_int = int(region)
                    CiudadService.validate_region_exists(region_int)
                except (ValueError, TypeError):
                    raise CiudadRequiredFieldError("region")

            truncated_descripcion = CiudadService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            CiudadService.validate_unique_description(data.get("descripcion"))

            if not serializer.is_valid():
                raise CiudadValidationError(serializer.errors)

            with transaction.atomic():
                ciudad = serializer.save()

                response_serializer = CiudadSerializer(ciudad)
                response_data = response_serializer.data

                return {
                    "message": "Ciudad creada exitosamente",
                    "data": response_data,
                }

        except (
            CiudadPermissionError,
            CiudadRequiredFieldError,
            CiudadValidationError,
            CiudadDuplicateError,
            CiudadRegionNotFoundError,
        ):
            raise
        except Exception as e:
            raise CiudadCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_ciudad_exists(ciudad: int) -> None:
        """Validar que la ciudad existe."""
        if not Ciudad.objects.filter(id=ciudad).exists():
            raise CiudadNotFoundError()

    @staticmethod
    def update_ciudad(
        user: "AbstractUser", ciudad_id: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar ciudad existente."""
        try:
            CiudadService.validate_permissions(user, "update")
            CiudadService.validate_ciudad_exists(ciudad_id)

            CiudadService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            # Validar que la región existe
            region = data.get("region")
            if region:
                try:
                    region_int = int(region)
                    CiudadService.validate_region_exists(region_int)
                except (ValueError, TypeError):
                    raise CiudadRequiredFieldError("region")

            truncated_descripcion = CiudadService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            CiudadService.validate_unique_description(
                data.get("descripcion"), exclude_id=ciudad_id
            )

            if not serializer.is_valid():
                raise CiudadValidationError(serializer.errors)

            with transaction.atomic():
                ciudad_obj = serializer.save()

                response_serializer = CiudadSerializer(ciudad_obj)
                response_data = response_serializer.data

                return {
                    "message": "Ciudad modificada exitosamente",
                    "data": response_data,
                }

        except (
            CiudadPermissionError,
            CiudadNotFoundError,
            CiudadRequiredFieldError,
            CiudadValidationError,
            CiudadDuplicateError,
            CiudadRegionNotFoundError,
        ):
            raise
        except Exception as e:
            raise CiudadUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_ciudad_not_in_use(ciudad: int) -> None:
        """Validar que la ciudad no esté siendo usada."""

        # Verificar si la ciudad está asociada a terceros
        if Tercero.objects.filter(ciudad=ciudad).exists():
            raise CiudadInUseError()

    @staticmethod
    def delete_ciudad(user: "AbstractUser", ciudad: int) -> Dict[str, Any]:
        """Eliminar ciudad."""
        try:
            CiudadService.validate_permissions(user, "delete")
            CiudadService.validate_ciudad_exists(ciudad)
            CiudadService.validate_ciudad_not_in_use(ciudad)

            # Guardar el ID antes de eliminar
            ciudad_id = ciudad

            # Obtener la ciudad antes de eliminarla
            ciudad_obj = Ciudad.objects.get(id=ciudad_id)

            with transaction.atomic():
                ciudad_obj.delete()

                return {
                    "message": "Ciudad eliminada exitosamente",
                    "data": {
                        "id": ciudad_id,
                    },
                }

        except (
            CiudadPermissionError,
            CiudadNotFoundError,
            CiudadInUseError,
        ):
            raise
        except Exception as e:
            raise CiudadDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_ciudad_by_id(user: "AbstractUser", ciudad: int) -> Dict[str, Any]:
        """Obtener ciudad por ID."""
        try:
            CiudadService.validate_permissions(user, "read")
            CiudadService.validate_ciudad_exists(ciudad)

            # Obtener la ciudad
            ciudad = Ciudad.objects.get(id=ciudad)

            response_serializer = CiudadSerializer(ciudad)
            response_data = response_serializer.data

            return {
                "message": "Información de ciudad",
                "data": response_data,
            }

        except (
            CiudadPermissionError,
            CiudadNotFoundError,
        ):
            raise
        except Exception as e:
            raise e

    @staticmethod
    def delete_all(request):
        """Eliminar todos las ciudades usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Ciudad,
                user=request.user,
                permission_name="common.delete_ciudad",
                model_name_plural="ciudades",
                request=request,
            )

            return result

        except Exception as e:
            raise CiudadDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya ciudades en uso e intente nuevamente",
            )
