"""
Servicios para el modelo DianImpuestoCigarrilloTarifa
"""

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_tarifa_impuesto_cigarrillo import (
    TarifaImpuestoCigarrilloCreateError,
    TarifaImpuestoCigarrilloDeleteError,
    TarifaImpuestoCigarrilloDuplicateError,
    TarifaImpuestoCigarrilloInvalidDataError,
    TarifaImpuestoCigarrilloNotFoundError,
    TarifaImpuestoCigarrilloPermissionError,
    TarifaImpuestoCigarrilloRequiredFieldError,
    TarifaImpuestoCigarrilloUpdateError,
    TarifaImpuestoCigarrilloValidationError,
)
from ewoa.inventory.models.tasa_impuestos import DianImpuestoCigarrilloTarifa
from ewoa.inventory.serializers.tasa_impuestos import (
    DianImpuestoCigarrilloTarifaSerializer,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class TarifaImpuestoCigarrilloService:
    """Servicio para manejar la lógica de negocio de DianImpuestoCigarrilloTarifa"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise TarifaImpuestoCigarrilloPermissionError()

        permission_map = {
            "create": "inventory.add_dianimpuestocigarrillotarifa",
            "read": "inventory.view_dianimpuestocigarrillotarifa",
            "update": "inventory.change_dianimpuestocigarrillotarifa",
            "delete": "inventory.delete_dianimpuestocigarrillotarifa",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TarifaImpuestoCigarrilloPermissionError()

    @staticmethod
    def validate_required_fields_create(data: Dict[str, Any]) -> None:
        """Validar campos requeridos para crear"""
        if not data.get("anio"):
            raise TarifaImpuestoCigarrilloRequiredFieldError("anio")
        if data.get("tarifa") is None:
            raise TarifaImpuestoCigarrilloRequiredFieldError("tarifa")

    @staticmethod
    def validate_required_fields_update(data: Dict[str, Any]) -> None:
        """Validar campos requeridos para actualizar"""
        if data.get("tarifa") is None:
            raise TarifaImpuestoCigarrilloRequiredFieldError("tarifa")

    @staticmethod
    def validate_anio_range(data: Dict[str, Any]) -> None:
        """Validar rango del año (2025-3000)"""
        anio = data.get("anio")
        if anio is not None:
            try:
                anio_int = int(anio)
                if anio_int < 2025 or anio_int > 3000:
                    raise TarifaImpuestoCigarrilloInvalidDataError(
                        "anio", message="Año no válido"
                    )
            except (ValueError, TypeError) as exc:
                raise TarifaImpuestoCigarrilloInvalidDataError(
                    "anio", message="Año no válido"
                ) from exc

    @staticmethod
    def validate_tarifa_value(data: Dict[str, Any]) -> None:
        """Validar que la tarifa sea mayor o igual a cero"""
        tarifa = data.get("tarifa")
        if tarifa is not None:
            try:
                tarifa_decimal = Decimal(str(tarifa))
                if tarifa_decimal < 0:
                    raise TarifaImpuestoCigarrilloInvalidDataError(
                        "tarifa", message="Tarifa no válida"
                    )
            except (ValueError, TypeError) as exc:
                raise TarifaImpuestoCigarrilloInvalidDataError(
                    "tarifa", message="Tarifa no válida"
                ) from exc

    @staticmethod
    def validate_tarifa_exists(tarifa_id: int) -> None:
        """Validar que la tarifa de impuesto cigarrillo existe"""
        if not DianImpuestoCigarrilloTarifa.objects.filter(id=tarifa_id).exists():
            raise TarifaImpuestoCigarrilloNotFoundError()

    @staticmethod
    def validate_unique_anio(data: Dict[str, Any], exclude_id: int = None) -> None:
        """Validar que el año sea único"""
        anio = data.get("anio")
        if anio:
            try:
                anio_int = int(anio)
                queryset = DianImpuestoCigarrilloTarifa.objects.filter(anio=anio_int)
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)
                if queryset.exists():
                    raise TarifaImpuestoCigarrilloDuplicateError(
                        "anio",
                        message="Tarifa impuesto existente",
                    )
            except (ValueError, TypeError) as exc:
                raise TarifaImpuestoCigarrilloInvalidDataError(
                    "anio", message="Año no válido"
                ) from exc

    @staticmethod
    @transaction.atomic
    def create_tarifa_impuesto_cigarrillo(
        user: "AbstractUser", serializer
    ) -> Dict[str, Any]:
        """Crear nueva tarifa de impuesto cigarrillo."""
        try:
            TarifaImpuestoCigarrilloService.validate_permissions(user, "create")

            TarifaImpuestoCigarrilloService.validate_required_fields_create(
                serializer.initial_data
            )

            data = serializer.initial_data.copy()

            # Validar año
            TarifaImpuestoCigarrilloService.validate_anio_range(data)

            # Validar tarifa
            TarifaImpuestoCigarrilloService.validate_tarifa_value(data)

            # Validar unicidad año
            TarifaImpuestoCigarrilloService.validate_unique_anio(data)

            # Actualizar initial_data con datos procesados
            serializer.initial_data = data

            if not serializer.is_valid():
                raise TarifaImpuestoCigarrilloValidationError(serializer.errors)

            tarifa_impuesto_cigarrillo = serializer.save()

            response_serializer = DianImpuestoCigarrilloTarifaSerializer(
                tarifa_impuesto_cigarrillo
            )
            response_data = response_serializer.data

            return {
                "message": "Tarifa de impuesto cigarrillo creada exitosamente",
                "data": response_data,
            }

        except (
            TarifaImpuestoCigarrilloPermissionError,
            TarifaImpuestoCigarrilloRequiredFieldError,
            TarifaImpuestoCigarrilloValidationError,
            TarifaImpuestoCigarrilloDuplicateError,
            TarifaImpuestoCigarrilloInvalidDataError,
        ):
            raise
        except Exception as e:
            raise TarifaImpuestoCigarrilloCreateError(str(e)) from e

    @staticmethod
    @transaction.atomic
    def update_tarifa_impuesto_cigarrillo(
        user: "AbstractUser", tarifa_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar tarifa de impuesto cigarrillo existente."""
        try:
            TarifaImpuestoCigarrilloService.validate_permissions(user, "update")
            TarifaImpuestoCigarrilloService.validate_tarifa_exists(tarifa_id)

            TarifaImpuestoCigarrilloService.validate_required_fields_update(
                serializer.initial_data
            )

            data = serializer.initial_data.copy()

            # Solo se puede modificar tarifa, no año
            # Eliminar este campo si viene en el request
            data.pop("anio", None)

            # Validar tarifa
            TarifaImpuestoCigarrilloService.validate_tarifa_value(data)

            # Actualizar initial_data con datos procesados
            serializer.initial_data = data

            if not serializer.is_valid():
                raise TarifaImpuestoCigarrilloValidationError(serializer.errors)

            tarifa_impuesto_cigarrillo = serializer.save()

            response_serializer = DianImpuestoCigarrilloTarifaSerializer(
                tarifa_impuesto_cigarrillo
            )
            response_data = response_serializer.data

            return {
                "message": "Tarifa de impuesto cigarrillo modificada exitosamente",
                "data": response_data,
            }

        except (
            TarifaImpuestoCigarrilloPermissionError,
            TarifaImpuestoCigarrilloNotFoundError,
            TarifaImpuestoCigarrilloRequiredFieldError,
            TarifaImpuestoCigarrilloValidationError,
            TarifaImpuestoCigarrilloInvalidDataError,
        ):
            raise
        except Exception as e:
            raise TarifaImpuestoCigarrilloUpdateError(str(e)) from e

    @staticmethod
    @transaction.atomic
    def delete_tarifa_impuesto_cigarrillo(
        user: "AbstractUser", tarifa_id: int
    ) -> Dict[str, Any]:
        """Eliminar tarifa de impuesto cigarrillo."""
        try:
            TarifaImpuestoCigarrilloService.validate_permissions(user, "delete")
            TarifaImpuestoCigarrilloService.validate_tarifa_exists(tarifa_id)

            tarifa_impuesto_cigarrillo = DianImpuestoCigarrilloTarifa.objects.get(
                id=tarifa_id
            )

            # Guardar datos antes de eliminar
            anio = tarifa_impuesto_cigarrillo.anio
            tarifa = tarifa_impuesto_cigarrillo.tarifa
            created_at = tarifa_impuesto_cigarrillo.created_at
            updated_at = tarifa_impuesto_cigarrillo.updated_at

            tarifa_impuesto_cigarrillo.delete()

            return {
                "message": "Tarifa de impuesto cigarrillo eliminada exitosamente",
                "data": {
                    "id": tarifa_id,
                    "anio": anio,
                    "tarifa": str(tarifa),
                    "created_at": created_at.isoformat() if created_at else None,
                    "updated_at": updated_at.isoformat() if updated_at else None,
                },
            }

        except (
            TarifaImpuestoCigarrilloPermissionError,
            TarifaImpuestoCigarrilloNotFoundError,
        ):
            raise
        except Exception as e:
            raise TarifaImpuestoCigarrilloDeleteError(str(e)) from e

    @staticmethod
    def get_tarifa_impuesto_cigarrillo_by_id(
        user: "AbstractUser", tarifa_id: int
    ) -> DianImpuestoCigarrilloTarifa:
        """Obtener tarifa de impuesto cigarrillo por ID."""
        try:
            TarifaImpuestoCigarrilloService.validate_permissions(user, "read")
            TarifaImpuestoCigarrilloService.validate_tarifa_exists(tarifa_id)
            return DianImpuestoCigarrilloTarifa.objects.get(id=tarifa_id)
        except (
            TarifaImpuestoCigarrilloPermissionError,
            TarifaImpuestoCigarrilloNotFoundError,
        ):
            raise
        except Exception as e:
            raise TarifaImpuestoCigarrilloValidationError(str(e)) from e

    @staticmethod
    def delete_all(request):
        """Eliminar todas las tarifas de impuesto cigarrillo usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianImpuestoCigarrilloTarifa,
                user=request.user,
                permission_name="inventory.delete_dianimpuestocigarrillotarifa",
                model_name_plural="tarifas de impuesto cigarrillo",
                request=request,
            )

            return result

        except Exception as e:
            raise TarifaImpuestoCigarrilloDeleteError(
                message=str(e),
                detail="Verifique que no haya tarifas de impuesto cigarrillo en uso e intente nuevamente",
            ) from e
