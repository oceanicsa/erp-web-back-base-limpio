"""
Servicios para el modelo DianIcuiTarifa
"""
from django.utils.translation import gettext as _

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_icui_detalle import (
    IcuiCreateError,
    IcuiDeleteError,
    IcuiDuplicateError,
    IcuiInUseError,
    IcuiNotFoundError,
    IcuiPermissionError,
    IcuiRequiredFieldError,
    IcuiUpdateError,
    IcuiValidationError,
)
from ewoa.inventory.models.tasa_impuestos import DianIcuiTarifa
from ewoa.inventory.serializers.tasa_impuestos import DianIcuiTarifaSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class IcuiService:
    """Servicio para manejar la lógica de negocio de DianIcuiTarifa"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise IcuiPermissionError()

        permission_map = {
            "create": "inventory.add_dianicuitarifa",
            "read": "inventory.view_dianicuitarifa",
            "update": "inventory.change_dianicuitarifa",
            "delete": "inventory.delete_dianicuitarifa",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise IcuiPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        if not data.get("anio"):
            raise IcuiRequiredFieldError("anio")
        if data.get("tarifa") is None:
            raise IcuiRequiredFieldError("tarifa")

    @staticmethod
    def validate_anio_range(data: Dict[str, Any]) -> None:
        """Validar rango del año (mayor a 2024)"""
        anio = data.get("anio")
        if anio is not None:
            try:
                anio_int = int(anio)
                if anio_int <= 2024:
                    raise IcuiValidationError(_("El año debe ser mayor a 2024"))
            except (ValueError, TypeError):
                raise IcuiValidationError(_("El año debe ser un número válido"))

    @staticmethod
    def validate_tarifa_positive(data: Dict[str, Any]) -> None:
        """Validar que la tarifa sea mayor a cero"""
        tarifa = data.get("tarifa")
        if tarifa is not None:
            try:
                tarifa_float = float(tarifa)
                if tarifa_float <= 0:
                    raise IcuiValidationError(_("La tarifa debe ser mayor a cero"))
            except (ValueError, TypeError):
                raise IcuiValidationError(_("La tarifa debe ser un número válido"))

    @staticmethod
    def validate_tarifa_exists(tarifa_id: int) -> None:
        """Validar que la tarifa ICUI existe."""
        if not DianIcuiTarifa.objects.filter(id=tarifa_id).exists():
            raise IcuiNotFoundError()

    @staticmethod
    def validate_unique_anio(data: Dict[str, Any], exclude_id: int = None) -> None:
        """Validar que el año sea único"""
        anio = data.get("anio")

        if anio:
            try:
                anio_int = int(anio)

                queryset = DianIcuiTarifa.objects.filter(anio=anio_int)
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)
                if queryset.exists():
                    raise IcuiDuplicateError(
                        "anio", message="Ya existe tarifa ICUI para este año"
                    )
            except (ValueError, TypeError):
                raise IcuiValidationError(_("El año debe ser un número válido"))

    @staticmethod
    def create_tarifa_icui(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crear nueva tarifa ICUI."""
        try:
            IcuiService.validate_permissions(user, "create")

            IcuiService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            IcuiService.validate_anio_range(data)
            IcuiService.validate_tarifa_positive(data)
            IcuiService.validate_unique_anio(data)

            if not serializer.is_valid():
                raise IcuiValidationError(serializer.errors)

            tarifa_icui = serializer.save()

            response_serializer = DianIcuiTarifaSerializer(tarifa_icui)
            response_data = response_serializer.data

            return {"message": "Tarifa ICUI creada exitosamente", "data": response_data}

        except (
            IcuiPermissionError,
            IcuiRequiredFieldError,
            IcuiValidationError,
            IcuiDuplicateError,
        ):
            raise
        except Exception as e:
            raise IcuiCreateError(str(e))

    @staticmethod
    def update_tarifa_icui(
        user: "AbstractUser", tarifa_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar tarifa ICUI existente."""
        try:
            IcuiService.validate_permissions(user, "update")
            IcuiService.validate_tarifa_exists(tarifa_id)

            IcuiService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            IcuiService.validate_anio_range(data)
            IcuiService.validate_tarifa_positive(data)
            IcuiService.validate_unique_anio(data, exclude_id=tarifa_id)

            if not serializer.is_valid():
                raise IcuiValidationError(serializer.errors)

            tarifa_icui = serializer.save()

            response_serializer = DianIcuiTarifaSerializer(tarifa_icui)
            response_data = response_serializer.data

            return {
                "message": "Tarifa ICUI modificada exitosamente",
                "data": response_data,
            }

        except (
            IcuiPermissionError,
            IcuiNotFoundError,
            IcuiRequiredFieldError,
            IcuiValidationError,
            IcuiDuplicateError,
        ):
            raise
        except Exception as e:
            raise IcuiUpdateError(str(e))

    @staticmethod
    def delete_tarifa_icui(user: "AbstractUser", tarifa_id: int) -> Dict[str, Any]:
        """Eliminar tarifa ICUI."""
        try:
            IcuiService.validate_permissions(user, "delete")
            IcuiService.validate_tarifa_exists(tarifa_id)

            DianIcuiTarifa.objects.get(id=tarifa_id).delete()

            return {
                "message": "Tarifa ICUI eliminada exitosamente",
                "data": {
                    "id": tarifa_id,
                },
            }

        except (
            IcuiPermissionError,
            IcuiNotFoundError,
            IcuiInUseError,
        ):
            raise
        except Exception as e:
            raise IcuiDeleteError(str(e))

    @staticmethod
    def get_tarifa_icui_by_id(user: "AbstractUser", tarifa_id: int) -> DianIcuiTarifa:
        """Obtener tarifa ICUI por ID."""
        try:
            IcuiService.validate_permissions(user, "read")
            IcuiService.validate_tarifa_exists(tarifa_id)
            return DianIcuiTarifa.objects.get(id=tarifa_id)
        except (
            IcuiPermissionError,
            IcuiNotFoundError,
        ):
            raise
        except Exception as e:
            raise IcuiValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos las tarifas ICUI usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianIcuiTarifa,
                user=request.user,
                permission_name="inventory.delete_dianicuitarifa",
                model_name_plural="tarifas ICUI",
                request=request,
            )

            return result

        except Exception as e:
            raise IcuiDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tarifas ICUI en uso e intente nuevamente",
            )
