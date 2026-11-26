from typing import TYPE_CHECKING, Any, Dict, List

from django.contrib.auth import get_user_model

from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_regimen_fiscal import (
    RegimenFiscalAlreadyExistsError,
    RegimenFiscalCreateError,
    RegimenFiscalDeleteError,
    RegimenFiscalInUseError,
    RegimenFiscalNotFoundError,
    RegimenFiscalPermissionError,
    RegimenFiscalRequiredFieldError,
    RegimenFiscalUpdateError,
    RegimenFiscalValidationError,
)
from ewoa.common.models.regimen import Regimen
from ewoa.common.serializers.regimen import RegimenSerializer

User = get_user_model()


class RegimenFiscalService:
    """Servicio para manejar la lógica de negocio de Régimen Fiscal"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise RegimenFiscalPermissionError()

        permission_map = {
            "create": "common.add_regimen",
            "read": "common.view_regimen",
            "update": "common.change_regimen",
            "delete": "common.delete_regimen",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if not user.has_perm(permission):
            raise RegimenFiscalPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        if not data.get("descripcion"):
            raise RegimenFiscalRequiredFieldError(campo="descripcion")

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar que la descripción sea única"""
        queryset = Regimen.objects.filter(descripcion__iexact=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise RegimenFiscalAlreadyExistsError(descripcion=descripcion)

    @staticmethod
    def create_regimen_fiscal(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nuevo régimen fiscal"""
        try:
            RegimenFiscalService.validate_permissions(user, "create")

            RegimenFiscalService.validate_required_fields(serializer.initial_data)

            RegimenFiscalService.validate_unique_description(
                serializer.initial_data["descripcion"]
            )

            if not serializer.is_valid():
                raise RegimenFiscalValidationError(serializer.errors)

            regimen_fiscal = serializer.save()

            response_serializer = RegimenSerializer(regimen_fiscal)
            response_data = response_serializer.data

            return {
                "message": "Régimen fiscal creado exitosamente",
                "data": response_data,
            }

        except (
            RegimenFiscalPermissionError,
            RegimenFiscalRequiredFieldError,
            RegimenFiscalAlreadyExistsError,
            RegimenFiscalCreateError,
            RegimenFiscalValidationError,
        ):
            raise
        except Exception as e:
            raise RegimenFiscalCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def update_regimen_fiscal(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Actualizar régimen fiscal existente"""
        try:
            RegimenFiscalService.validate_permissions(user, "update")

            regimen_fiscal_id = serializer.initial_data.get("id")
            if not regimen_fiscal_id:
                raise RegimenFiscalNotFoundError()

            try:
                regimen_fiscal = Regimen.objects.get(id=regimen_fiscal_id)
            except Regimen.DoesNotExist:
                raise RegimenFiscalNotFoundError()

            RegimenFiscalService.validate_required_fields(serializer.initial_data)

            RegimenFiscalService.validate_unique_description(
                serializer.initial_data["descripcion"], exclude_id=regimen_fiscal_id
            )

            if not serializer.is_valid():
                raise RegimenFiscalValidationError(serializer.errors)

            regimen_fiscal = serializer.save()

            response_serializer = RegimenSerializer(regimen_fiscal)
            response_data = response_serializer.data

            return {
                "message": "Régimen fiscal modificado exitosamente",
                "data": response_data,
            }

        except (
            RegimenFiscalPermissionError,
            RegimenFiscalRequiredFieldError,
            RegimenFiscalAlreadyExistsError,
            RegimenFiscalUpdateError,
            RegimenFiscalNotFoundError,
            RegimenFiscalValidationError,
        ):
            raise
        except Exception as e:
            raise RegimenFiscalUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def delete_regimen_fiscal(
        user: "AbstractUser", regimen_fiscal_id: int
    ) -> Dict[str, Any]:
        """Eliminar régimen fiscal"""
        try:
            RegimenFiscalService.validate_permissions(user, "delete")

            try:
                regimen_fiscal = Regimen.objects.get(id=regimen_fiscal_id)
            except Regimen.DoesNotExist:
                raise RegimenFiscalNotFoundError()

            if (
                hasattr(regimen_fiscal, "tercero_set")
                and regimen_fiscal.tercero_set.exists()
            ):
                raise RegimenFiscalInUseError()

            regimen_fiscal_data = {
                "id": regimen_fiscal.id,
                "descripcion": regimen_fiscal.descripcion,
            }

            regimen_fiscal.delete()

            return {
                "message": "Régimen fiscal eliminado exitosamente",
                "data": regimen_fiscal_data,
            }

        except (
            RegimenFiscalPermissionError,
            RegimenFiscalNotFoundError,
            RegimenFiscalInUseError,
        ):
            raise
        except Exception as e:
            raise RegimenFiscalDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_regimen_fiscal_by_id(
        user: "AbstractUser", regimen_fiscal_id: int
    ) -> Dict[str, Any]:
        """Obtener régimen fiscal por ID con validación de permisos"""
        try:
            RegimenFiscalService.validate_permissions(user, "read")

            try:
                regimen_fiscal = Regimen.objects.get(id=regimen_fiscal_id)
            except Regimen.DoesNotExist:
                raise RegimenFiscalNotFoundError()

            serializer = RegimenSerializer(regimen_fiscal)
            response_data = serializer.data

            return {"message": "Información de régimen fiscal", "data": response_data}

        except (RegimenFiscalPermissionError, RegimenFiscalNotFoundError):
            raise
        except Exception as e:
            raise RegimenFiscalNotFoundError()

    @staticmethod
    def delete_all(request):
        """Eliminar todos los regimenes usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Regimen,
                user=request.user,
                permission_name="common.delete_regimen",
                model_name_plural="regimenes",
                request=request,
            )

            return result

        except Exception as e:
            raise RegimenFiscalDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya regimenes en uso e intente nuevamente",
            )
