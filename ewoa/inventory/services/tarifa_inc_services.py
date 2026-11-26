"""
Servicios para el modelo DianTarifaInc
"""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_tarifa_inc import (
    TarifaIncCreateError,
    TarifaIncDeleteError,
    TarifaIncDuplicateError,
    TarifaIncInUseError,
    TarifaIncNotFoundError,
    TarifaIncPermissionError,
    TarifaIncRequiredFieldError,
    TarifaIncUpdateError,
    TarifaIncValidationError,
)
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc
from ewoa.inventory.serializers.tasa_impuestos import DianTarifaIncSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class TarifaIncService:
    """Servicio para manejar la lógica de negocio de DianTarifaInc"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise TarifaIncPermissionError()

        permission_map = {
            "create": "inventory.add_diantarifainc",
            "read": "inventory.view_diantarifainc",
            "update": "inventory.change_diantarifainc",
            "delete": "inventory.delete_diantarifainc",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TarifaIncPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        if not data.get("descripcion"):
            raise TarifaIncRequiredFieldError("descripcion")
        if data.get("porcentaje") is None:
            raise TarifaIncRequiredFieldError("porcentaje")

    @staticmethod
    def validate_porcentaje_range(data: Dict[str, Any]) -> None:
        """Validar rango del porcentaje"""
        porcentaje = data.get("porcentaje")
        if porcentaje is not None:
            try:
                porcentaje_float = float(porcentaje)
                if porcentaje_float < 0 or porcentaje_float > 100:
                    raise TarifaIncValidationError(
                        "El porcentaje debe estar entre 0 y 100"
                    )
            except (ValueError, TypeError):
                raise TarifaIncValidationError(
                    "El porcentaje debe ser un número válido"
                )

    @staticmethod
    def validate_tarifa_exists(tarifa_id: int) -> None:
        """Validar que la tarifa INC existe."""
        if not DianTarifaInc.objects.filter(id=tarifa_id).exists():
            raise TarifaIncNotFoundError()

    @staticmethod
    def validate_unique_description(
        data: Dict[str, Any], exclude_id: int = None
    ) -> None:
        """Validar que la descripción sea única"""
        descripcion = data.get("descripcion")
        queryset = DianTarifaInc.objects.filter(descripcion__iexact=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)
        if queryset.exists():
            raise TarifaIncDuplicateError(
                "descripcion", message="Ya existe una tarifa INC con esta descripción"
            )

    @staticmethod
    def validate_unique_porcentaje(
        data: Dict[str, Any], exclude_id: int = None
    ) -> None:
        """Validar que el porcentaje sea único"""
        porcentaje = data.get("porcentaje")
        if porcentaje is not None:
            try:
                porcentaje_float = float(porcentaje)
                queryset = DianTarifaInc.objects.filter(porcentaje=porcentaje_float)
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)
                if queryset.exists():
                    raise TarifaIncDuplicateError(
                        "porcentaje",
                        message="Ya existe una tarifa INC con este porcentaje",
                    )
            except (ValueError, TypeError):
                raise TarifaIncValidationError(
                    "El porcentaje debe ser un número válido"
                )

    @staticmethod
    def create_tarifa_inc(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crear nueva tarifa INC."""
        try:
            TarifaIncService.validate_permissions(user, "create")

            TarifaIncService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            TarifaIncService.validate_porcentaje_range(data)
            TarifaIncService.validate_unique_description(data)
            TarifaIncService.validate_unique_porcentaje(data)

            if not serializer.is_valid():
                raise TarifaIncValidationError(serializer.errors)

            tarifa_inc = serializer.save()

            response_serializer = DianTarifaIncSerializer(tarifa_inc)
            response_data = response_serializer.data

            return {"message": "Tarifa INC creada exitosamente", "data": response_data}

        except (
            TarifaIncPermissionError,
            TarifaIncRequiredFieldError,
            TarifaIncValidationError,
            TarifaIncDuplicateError,
        ):
            raise
        except Exception as e:
            raise TarifaIncCreateError(str(e))

    @staticmethod
    def update_tarifa_inc(
        user: "AbstractUser", tarifa_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar tarifa INC existente."""
        try:
            TarifaIncService.validate_permissions(user, "update")
            TarifaIncService.validate_tarifa_exists(tarifa_id)

            TarifaIncService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            TarifaIncService.validate_porcentaje_range(data)
            TarifaIncService.validate_unique_description(data, exclude_id=tarifa_id)
            TarifaIncService.validate_unique_porcentaje(data, exclude_id=tarifa_id)

            if not serializer.is_valid():
                raise TarifaIncValidationError(serializer.errors)

            tarifa_inc = serializer.save()

            response_serializer = DianTarifaIncSerializer(tarifa_inc)
            response_data = response_serializer.data

            return {
                "message": "Tarifa INC modificada exitosamente",
                "data": response_data,
            }

        except (
            TarifaIncPermissionError,
            TarifaIncNotFoundError,
            TarifaIncRequiredFieldError,
            TarifaIncValidationError,
            TarifaIncDuplicateError,
        ):
            raise
        except Exception as e:
            raise TarifaIncUpdateError(str(e))

    @staticmethod
    def delete_tarifa_inc(user: "AbstractUser", tarifa_id: int) -> Dict[str, Any]:
        """Eliminar tarifa INC."""
        try:
            TarifaIncService.validate_permissions(user, "delete")
            TarifaIncService.validate_tarifa_exists(tarifa_id)

            tarifa_inc = DianTarifaInc.objects.get(id=tarifa_id)

            # Verificar si está en uso (productos)
            if (
                hasattr(tarifa_inc, "producto_tarifa_inc")
                and tarifa_inc.producto_tarifa_inc.exists()
            ):
                raise TarifaIncInUseError()

            # Verificar si está en uso (pap productos)
            if (
                hasattr(tarifa_inc, "pap_producto_tarifa_inc")
                and tarifa_inc.pap_producto_tarifa_inc.exists()
            ):
                raise TarifaIncInUseError()

            descripcion = tarifa_inc.descripcion
            porcentaje = tarifa_inc.porcentaje

            tarifa_inc.delete()

            return {
                "message": "Tarifa INC eliminada exitosamente",
                "data": {
                    "id": tarifa_id,
                    "descripcion": descripcion,
                    "porcentaje": str(porcentaje),
                },
            }

        except (
            TarifaIncPermissionError,
            TarifaIncNotFoundError,
            TarifaIncInUseError,
        ):
            raise
        except Exception as e:
            raise TarifaIncDeleteError(str(e))

    @staticmethod
    def get_tarifa_inc_by_id(user: "AbstractUser", tarifa_id: int) -> DianTarifaInc:
        """Obtener tarifa INC por ID."""
        try:
            TarifaIncService.validate_permissions(user, "read")
            TarifaIncService.validate_tarifa_exists(tarifa_id)
            return DianTarifaInc.objects.get(id=tarifa_id)
        except (
            TarifaIncPermissionError,
            TarifaIncNotFoundError,
        ):
            raise
        except Exception as e:
            raise TarifaIncValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos las tarifas INC usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianTarifaInc,
                user=request.user,
                permission_name="inventory.delete_diantarifainc",
                model_name_plural="tarifas INC",
                request=request,
            )

            return result

        except Exception as e:
            raise TarifaIncDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tarifas INC en uso e intente nuevamente",
            )
