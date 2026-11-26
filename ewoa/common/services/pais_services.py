"""Servicios para País."""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_pais import (
    PaisCreateError,
    PaisDeleteError,
    PaisDuplicateError,
    PaisInUseError,
    PaisNotFoundError,
    PaisPermissionError,
    PaisRequiredFieldError,
    PaisUpdateError,
    PaisValidationError,
)
from ewoa.common.models.pais import Pais, Region
from ewoa.common.models.tercero import Tercero
from ewoa.common.serializers.pais import PaisSerializer
from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class PaisService:
    """Servicio para manejar la lógica de negocio de País."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise PaisPermissionError()

        permission_map = {
            "create": "common.add_pais",
            "read": "common.view_pais",
            "update": "common.change_pais",
            "delete": "common.delete_pais",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise PaisPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos."""
        required_fields = ["descripcion"]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise PaisRequiredFieldError(field)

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

        queryset = Pais.objects.filter(descripcion=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise PaisDuplicateError("descripcion")

    @staticmethod
    def create_pais(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nuevo país."""
        try:
            PaisService.validate_permissions(user, "create")

            PaisService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            truncated_descripcion = PaisService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            PaisService.validate_unique_description(data.get("descripcion"))

            if not serializer.is_valid():
                raise PaisValidationError(serializer.errors)

            with transaction.atomic():
                pais = serializer.save()

                response_serializer = PaisSerializer(pais)
                response_data = response_serializer.data

                return {
                    "message": "País creado exitosamente",
                    "data": response_data,
                }

        except (
            PaisPermissionError,
            PaisRequiredFieldError,
            PaisValidationError,
            PaisDuplicateError,
        ):
            raise
        except Exception as e:
            raise PaisCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_pais_exists(pais: int) -> None:
        """Validar que el país existe."""
        if not Pais.objects.filter(id=pais).exists():
            raise PaisNotFoundError()

    @staticmethod
    def update_pais(user: "AbstractUser", pais: int, serializer: Any) -> Dict[str, Any]:
        """Actualizar país existente."""
        try:
            PaisService.validate_permissions(user, "update")
            PaisService.validate_pais_exists(pais)

            PaisService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            truncated_descripcion = PaisService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            PaisService.validate_unique_description(
                data.get("descripcion"), exclude_id=pais
            )

            if not serializer.is_valid():
                raise PaisValidationError(serializer.errors)

            with transaction.atomic():
                pais = serializer.save()

                response_serializer = PaisSerializer(pais)
                response_data = response_serializer.data

                return {
                    "message": "País modificado exitosamente",
                    "data": response_data,
                }

        except (
            PaisPermissionError,
            PaisNotFoundError,
            PaisRequiredFieldError,
            PaisValidationError,
            PaisDuplicateError,
        ):
            raise
        except Exception as e:
            raise PaisUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_pais_not_in_use(pais: int) -> None:
        """Validar que el país no esté siendo usado."""

        # Verificar si el país está asociado a Regions
        if Region.objects.filter(pais=pais).exists():
            raise PaisInUseError()

        # Verificar si el país está asociado a terceros a través de ciudad -> region -> pais
        if Tercero.objects.filter(ciudad__region__pais=pais).exists():
            raise PaisInUseError()

    @staticmethod
    def delete_pais(user: "AbstractUser", pais: int) -> Dict[str, Any]:
        """Eliminar país."""
        try:
            PaisService.validate_permissions(user, "delete")
            PaisService.validate_pais_exists(pais)
            PaisService.validate_pais_not_in_use(pais)

            # Guardar el ID antes de eliminar
            pais_id = pais

            # Obtener el país antes de eliminarlo
            pais_obj = Pais.objects.get(id=pais_id)

            with transaction.atomic():
                pais_obj.delete()

                return {
                    "message": "País eliminado exitosamente",
                    "data": {
                        "id": pais_id,
                    },
                }

        except (
            PaisPermissionError,
            PaisNotFoundError,
            PaisInUseError,
        ):
            raise
        except Exception as e:
            raise PaisDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_pais_by_id(user: "AbstractUser", pais: int) -> Dict[str, Any]:
        """Obtener país por ID."""
        try:
            PaisService.validate_permissions(user, "read")
            PaisService.validate_pais_exists(pais)

            # Obtener el país
            pais = Pais.objects.get(id=pais)

            response_serializer = PaisSerializer(pais)
            response_data = response_serializer.data

            return {
                "message": "Información de país",
                "data": response_data,
            }

        except (
            PaisPermissionError,
            PaisNotFoundError,
        ):
            raise
        except Exception as e:
            raise e

    @staticmethod
    def delete_all(request):
        """Eliminar todos las países usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Pais,
                user=request.user,
                permission_name="common.delete_pais",
                model_name_plural="países",
                request=request,
            )

            return result

        except Exception as e:
            raise PaisDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya países en uso e intente nuevamente",
            )
