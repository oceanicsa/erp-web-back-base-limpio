from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model

from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()

from ewoa.common.errors.errores_actividad_economica import (
    ActividadEconomicaAlreadyExistsError,
    ActividadEconomicaCreateError,
    ActividadEconomicaDeleteError,
    ActividadEconomicaInUseError,
    ActividadEconomicaNotFoundError,
    ActividadEconomicaPermissionError,
    ActividadEconomicaRequiredFieldError,
    ActividadEconomicaUpdateError,
    ActividadEconomicaValidationError,
)
from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.serializers.actividad_economica import ActividadEconomicaSerializer

User = get_user_model()


class ActividadEconomicaService:
    """Servicio para manejar la lógica de negocio de Actividad Económica"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise ActividadEconomicaPermissionError()

        permission_map = {
            "create": "common.add_actividadeconomica",
            "read": "common.view_actividadeconomica",
            "update": "common.change_actividadeconomica",
            "delete": "common.delete_actividadeconomica",
        }

        permission = permission_map.get(action)
        if not permission:
            raise ActividadEconomicaPermissionError()

        if not user.has_perm(permission):
            raise ActividadEconomicaPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        if not data.get("codigo"):
            raise ActividadEconomicaRequiredFieldError(campo="codigo")
        if not data.get("descripcion"):
            raise ActividadEconomicaRequiredFieldError(campo="descripcion")

    @staticmethod
    def validate_unique_code(codigo: str, exclude_id: int = None) -> None:
        """Validar que el código sea único"""
        queryset = ActividadEconomica.objects.filter(codigo__iexact=codigo)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise ActividadEconomicaAlreadyExistsError(codigo=codigo)

    @staticmethod
    def create_actividad_economica(
        user: "AbstractUser", serializer: Any
    ) -> Dict[str, Any]:
        """Crear nueva actividad económica"""
        try:
            ActividadEconomicaService.validate_permissions(user, "create")

            ActividadEconomicaService.validate_required_fields(serializer.initial_data)

            ActividadEconomicaService.validate_unique_code(
                serializer.initial_data["codigo"]
            )

            if not serializer.is_valid():
                raise ActividadEconomicaValidationError(mensaje=serializer.errors)

            actividad_economica = serializer.save()

            response_serializer = ActividadEconomicaSerializer(actividad_economica)
            response_data = response_serializer.data

            return {
                "message": "Actividad económica creada exitosamente",
                "data": response_data,
            }

        except (
            ActividadEconomicaPermissionError,
            ActividadEconomicaRequiredFieldError,
            ActividadEconomicaAlreadyExistsError,
            ActividadEconomicaCreateError,
            ActividadEconomicaValidationError,
        ):
            raise
        except Exception as e:
            raise ActividadEconomicaCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def update_actividad_economica(
        user: "AbstractUser", serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar actividad económica existente"""
        try:
            ActividadEconomicaService.validate_permissions(user, "update")
            try:
                actividad_economica_id = int(serializer.initial_data.get("id"))
            except (ValueError, TypeError):
                raise ActividadEconomicaNotFoundError()

            try:
                actividad_economica = ActividadEconomica.objects.get(
                    id=actividad_economica_id
                )
            except ActividadEconomica.DoesNotExist:
                raise ActividadEconomicaNotFoundError()

            ActividadEconomicaService.validate_required_fields(serializer.initial_data)

            ActividadEconomicaService.validate_unique_code(
                serializer.initial_data["codigo"], exclude_id=actividad_economica_id
            )

            if not serializer.is_valid():
                raise ActividadEconomicaValidationError(mensaje=serializer.errors)

            actividad_economica = serializer.update(
                actividad_economica, serializer.validated_data
            )

            response_serializer = ActividadEconomicaSerializer(actividad_economica)
            response_data = response_serializer.data

            return {
                "message": "Actividad económica modificada exitosamente",
                "data": response_data,
            }

        except (
            ActividadEconomicaPermissionError,
            ActividadEconomicaRequiredFieldError,
            ActividadEconomicaAlreadyExistsError,
            ActividadEconomicaUpdateError,
            ActividadEconomicaNotFoundError,
            ActividadEconomicaValidationError,
        ):
            raise
        except Exception as e:
            raise ActividadEconomicaUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def delete_actividad_economica(
        user: "AbstractUser", actividad_economica_id: int
    ) -> Dict[str, Any]:
        """Eliminar actividad económica"""
        try:
            ActividadEconomicaService.validate_permissions(user, "delete")

            try:
                actividad_economica = ActividadEconomica.objects.get(
                    id=actividad_economica_id
                )
            except ActividadEconomica.DoesNotExist:
                raise ActividadEconomicaNotFoundError()

            if (
                hasattr(actividad_economica, "tercero_set")
                and actividad_economica.tercero_set.exists()
            ):
                raise ActividadEconomicaInUseError()

            actividad_economica_data = {
                "id": actividad_economica.id,
            }

            actividad_economica.delete()

            return {
                "message": "Actividad económica eliminada exitosamente",
                "data": actividad_economica_data,
            }

        except (
            ActividadEconomicaPermissionError,
            ActividadEconomicaNotFoundError,
            ActividadEconomicaInUseError,
        ):
            raise
        except Exception as e:
            raise ActividadEconomicaDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_actividad_economica_by_id(
        user: "AbstractUser", actividad_economica_id: int
    ) -> Dict[str, Any]:
        """Obtener actividad económica por ID con validación de permisos"""
        try:
            ActividadEconomicaService.validate_permissions(user, "read")

            try:
                actividad_economica = ActividadEconomica.objects.get(
                    id=actividad_economica_id
                )
            except ActividadEconomica.DoesNotExist:
                raise ActividadEconomicaNotFoundError()

            serializer = ActividadEconomicaSerializer(actividad_economica)
            response_data = serializer.data

            return {
                "message": "Información de actividad económica",
                "data": response_data,
            }

        except (ActividadEconomicaPermissionError, ActividadEconomicaNotFoundError):
            raise
        except Exception as e:
            raise ActividadEconomicaNotFoundError()

    @staticmethod
    def delete_all(request):
        """Eliminar todos las actividades económicas usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=ActividadEconomica,
                user=request.user,
                permission_name="common.delete_actividadeconomica",
                model_name_plural="actividades económicas",
                request=request,
            )

            return result

        except Exception as e:
            raise ActividadEconomicaDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya actividades económicas en uso e intente nuevamente",
            )
