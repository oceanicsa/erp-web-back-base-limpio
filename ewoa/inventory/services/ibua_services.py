"""
Servicios para el modelo DianIbuaTarifa
"""
from django.utils.translation import gettext as _

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_ibua import (
    IbuaCreateError,
    IbuaDeleteError,
    IbuaDuplicateError,
    IbuaInUseError,
    IbuaNotFoundError,
    IbuaPermissionError,
    IbuaRequiredFieldError,
    IbuaUpdateError,
    IbuaValidationError,
)
from ewoa.inventory.models.tasa_impuestos import DianIbuaImpuesto, DianIbuaTarifa
from ewoa.inventory.serializers.tasa_impuestos import DianIbuaTarifaSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class IbuaService:
    """Servicio para manejar la lógica de negocio de DianIbuaTarifa"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise IbuaPermissionError()

        permission_map = {
            "create": "inventory.add_dianibuatarifa",
            "read": "inventory.view_dianibuatarifa",
            "update": "inventory.change_dianibuatarifa",
            "delete": "inventory.delete_dianibuatarifa",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise IbuaPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        if not data.get("anio"):
            raise IbuaRequiredFieldError("anio")
        if not data.get("ibua_rango_gramo"):
            raise IbuaRequiredFieldError("ibua_rango_gramo")
        if data.get("tarifa") is None:
            raise IbuaRequiredFieldError("tarifa")

    @staticmethod
    def validate_anio_range(data: Dict[str, Any]) -> None:
        """Validar rango del año (2025-3000)"""
        anio = data.get("anio")
        if anio is not None:
            try:
                anio_int = int(anio)
                if anio_int < 2025 or anio_int > 3000:
                    raise IbuaValidationError(_("El año debe estar entre 2025 y 3000"))
            except (ValueError, TypeError):
                raise IbuaValidationError(_("El año debe ser un número válido"))

    @staticmethod
    def validate_tarifa_value(data: Dict[str, Any]) -> None:
        """Validar que la tarifa sea mayor o igual a cero"""
        tarifa = data.get("tarifa")
        if tarifa is not None:
            try:
                tarifa_float = float(tarifa)
                if tarifa_float < 0:
                    raise IbuaValidationError(
                        _("La tarifa debe ser mayor o igual a cero")
                    )
            except (ValueError, TypeError):
                raise IbuaValidationError(_("La tarifa debe ser un número válido"))

    @staticmethod
    def validate_ibua_rango_exists(data: Dict[str, Any]) -> None:
        """Validar que el rango de gramos IBUA existe"""
        ibua_rango_id = data.get("ibua_rango_gramo")
        if ibua_rango_id:
            try:
                ibua_rango_id_int = int(ibua_rango_id)
                if not DianIbuaImpuesto.objects.filter(id=ibua_rango_id_int).exists():
                    raise IbuaValidationError(
                        "El rango de gramos IBUA especificado no existe"
                    )
            except (ValueError, TypeError):
                raise IbuaValidationError(
                    "El ID del rango de gramos debe ser un número válido"
                )

    @staticmethod
    def validate_tarifa_exists(tarifa_id: int) -> None:
        """Validar que la tarifa IBUA existe."""
        if not DianIbuaTarifa.objects.filter(id=tarifa_id).exists():
            raise IbuaNotFoundError()

    @staticmethod
    def validate_unique_anio_rango(
        data: Dict[str, Any], exclude_id: int = None
    ) -> None:
        """Validar que la combinación año-rango sea única"""
        anio = data.get("anio")
        ibua_rango_id = data.get("ibua_rango_gramo")

        if anio and ibua_rango_id:
            try:
                anio_int = int(anio)
                ibua_rango_id_int = int(ibua_rango_id)

                queryset = DianIbuaTarifa.objects.filter(
                    anio=anio_int, ibua_rango_gramo=ibua_rango_id_int
                )
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)
                if queryset.exists():
                    raise IbuaDuplicateError(
                        "anio", message="Ya existe tarifa IBUA para este año y rango"
                    )
            except (ValueError, TypeError):
                raise IbuaValidationError(
                    "Los valores de año y rango deben ser números válidos"
                )

    @staticmethod
    def create_tarifa_ibua(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crear nueva tarifa IBUA."""
        try:
            IbuaService.validate_permissions(user, "create")

            IbuaService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            IbuaService.validate_anio_range(data)
            IbuaService.validate_tarifa_value(data)
            IbuaService.validate_ibua_rango_exists(data)
            IbuaService.validate_unique_anio_rango(data)

            if not serializer.is_valid():
                raise IbuaValidationError(serializer.errors)

            tarifa_ibua = serializer.save()

            response_serializer = DianIbuaTarifaSerializer(tarifa_ibua)
            response_data = response_serializer.data

            return {"message": "Tarifa IBUA creada exitosamente", "data": response_data}

        except (
            IbuaPermissionError,
            IbuaRequiredFieldError,
            IbuaValidationError,
            IbuaDuplicateError,
        ):
            raise
        except Exception as e:
            raise IbuaCreateError(str(e))

    @staticmethod
    def update_tarifa_ibua(
        user: "AbstractUser", tarifa_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar tarifa IBUA existente."""
        try:
            IbuaService.validate_permissions(user, "update")
            IbuaService.validate_tarifa_exists(tarifa_id)

            IbuaService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            IbuaService.validate_anio_range(data)
            IbuaService.validate_tarifa_value(data)
            IbuaService.validate_ibua_rango_exists(data)
            IbuaService.validate_unique_anio_rango(data, exclude_id=tarifa_id)

            if not serializer.is_valid():
                raise IbuaValidationError(serializer.errors)

            tarifa_ibua = serializer.save()

            response_serializer = DianIbuaTarifaSerializer(tarifa_ibua)
            response_data = response_serializer.data

            return {
                "message": "Tarifa IBUA modificada exitosamente",
                "data": response_data,
            }

        except (
            IbuaPermissionError,
            IbuaNotFoundError,
            IbuaRequiredFieldError,
            IbuaValidationError,
            IbuaDuplicateError,
        ):
            raise
        except Exception as e:
            raise IbuaUpdateError(str(e))

    @staticmethod
    def delete_tarifa_ibua(user: "AbstractUser", tarifa_id: int) -> Dict[str, Any]:
        """Eliminar tarifa IBUA."""
        try:
            IbuaService.validate_permissions(user, "delete")
            IbuaService.validate_tarifa_exists(tarifa_id)

            tarifa_ibua = DianIbuaTarifa.objects.get(id=tarifa_id)

            # Verificar si está en uso (productos)
            if (
                hasattr(tarifa_ibua, "producto_tarifa_ibua")
                and tarifa_ibua.producto_tarifa_ibua.exists()
            ):
                raise IbuaInUseError()

            # Verificar si está en uso (pap productos)
            if (
                hasattr(tarifa_ibua, "pap_producto_tarifa_ibua")
                and tarifa_ibua.pap_producto_tarifa_ibua.exists()
            ):
                raise IbuaInUseError()

            tarifa_ibua.delete()

            return {
                "message": "Tarifa IBUA eliminada exitosamente",
                "data": {
                    "id": tarifa_id,
                },
            }

        except (
            IbuaPermissionError,
            IbuaNotFoundError,
            IbuaInUseError,
        ):
            raise
        except Exception as e:
            raise IbuaDeleteError(str(e))

    @staticmethod
    def get_tarifa_ibua_by_id(user: "AbstractUser", tarifa_id: int) -> DianIbuaTarifa:
        """Obtener tarifa IBUA por ID."""
        try:
            IbuaService.validate_permissions(user, "read")
            IbuaService.validate_tarifa_exists(tarifa_id)
            return DianIbuaTarifa.objects.get(id=tarifa_id)
        except (
            IbuaPermissionError,
            IbuaNotFoundError,
        ):
            raise
        except Exception as e:
            raise IbuaValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos las tarifas IBUA usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianIbuaTarifa,
                user=request.user,
                permission_name="inventory.delete_dianibuatarifa",
                model_name_plural="tarifas IBUA",
                request=request,
            )

            return result

        except Exception as e:
            raise IbuaDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tarifas IBUA en uso e intente nuevamente",
            )
