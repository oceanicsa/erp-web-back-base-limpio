"""
Servicios para el modelo DianImpuestoLicorTarifa
"""

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_tipo_impuesto_licor import (
    TipoImpuestoLicorCreateError,
    TipoImpuestoLicorDeleteError,
    TipoImpuestoLicorDuplicateError,
    TipoImpuestoLicorInvalidDataError,
    TipoImpuestoLicorNotFoundError,
    TipoImpuestoLicorPermissionError,
    TipoImpuestoLicorRequiredFieldError,
    TipoImpuestoLicorUpdateError,
    TipoImpuestoLicorValidationError,
)
from ewoa.inventory.models.tasa_impuestos import (
    DianImpuestoLicorTarifa,
    DianTiposImpuestoLicorTipo,
)
from ewoa.inventory.serializers.tasa_impuestos import (
    DianImpuestoLicorTarifaReadSerializer,
    DianImpuestoLicorTarifaSerializer,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class TarifaImpuestoLicorService:
    """Servicio para manejar la lógica de negocio de DianImpuestoLicorTarifa"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise TipoImpuestoLicorPermissionError()

        permission_map = {
            "create": "inventory.add_dianimpuestolicortarifa",
            "read": "inventory.view_dianimpuestolicortarifa",
            "update": "inventory.change_dianimpuestolicortarifa",
            "delete": "inventory.delete_dianimpuestolicortarifa",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TipoImpuestoLicorPermissionError()

    @staticmethod
    def validate_required_fields_create(data: Dict[str, Any]) -> None:
        """Validar campos requeridos para crear"""
        if not data.get("anio"):
            raise TipoImpuestoLicorRequiredFieldError("anio")
        if not data.get("impuesto_licor_tipo"):
            raise TipoImpuestoLicorRequiredFieldError("impuesto tipo licor")
        if data.get("tarifa") is None:
            raise TipoImpuestoLicorRequiredFieldError("tarifa")

    @staticmethod
    def validate_required_fields_update(data: Dict[str, Any]) -> None:
        """Validar campos requeridos para actualizar"""
        if data.get("tarifa") is None:
            raise TipoImpuestoLicorRequiredFieldError("tarifa")

    @staticmethod
    def validate_anio_range(data: Dict[str, Any]) -> None:
        """Validar rango del año (2025-3000)"""
        anio = data.get("anio")
        if anio is not None:
            try:
                anio_int = int(anio)
                if anio_int < 2025 or anio_int > 3000:
                    raise TipoImpuestoLicorInvalidDataError(
                        "anio", message="Año no válido"
                    )
            except (ValueError, TypeError):
                raise TipoImpuestoLicorInvalidDataError("anio", message="Año no válido")

    @staticmethod
    def validate_tarifa_value(data: Dict[str, Any]) -> None:
        """Validar que la tarifa sea mayor o igual a cero"""
        tarifa = data.get("tarifa")
        if tarifa is not None:
            try:
                tarifa_decimal = Decimal(str(tarifa))
                if tarifa_decimal < 0:
                    raise TipoImpuestoLicorInvalidDataError(
                        "tarifa", message="Tarifa no válida"
                    )
            except (ValueError, TypeError) as exc:
                raise TipoImpuestoLicorInvalidDataError(
                    "tarifa", message="Tarifa no válida"
                ) from exc

    @staticmethod
    def validate_tipo_impuesto_exists(tipo_id: int) -> None:
        """Validar que el tipo de impuesto licor existe"""
        if not DianTiposImpuestoLicorTipo.objects.filter(id=tipo_id).exists():
            raise TipoImpuestoLicorNotFoundError()

    @staticmethod
    def validate_tarifa_exists(tarifa_id: int) -> None:
        """Validar que la tarifa de impuesto licor existe"""
        if not DianImpuestoLicorTarifa.objects.filter(id=tarifa_id).exists():
            raise TipoImpuestoLicorNotFoundError()

    @staticmethod
    def validate_unique_anio_tipo(data: Dict[str, Any], exclude_id: int = None) -> None:
        """Validar que la combinación año + tipo de impuesto sea única"""
        anio = data.get("anio")
        tipo_impuesto_id = data.get("impuesto_licor_tipo")

        if anio and tipo_impuesto_id:
            try:
                anio_int = int(anio)
                tipo_id_int = int(tipo_impuesto_id)

                queryset = DianImpuestoLicorTarifa.objects.filter(
                    anio=anio_int, impuesto_licor_tipo_id=tipo_id_int
                )
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)
                if queryset.exists():
                    raise TipoImpuestoLicorDuplicateError(
                        "anio",
                        message="Tarifa de impuesto existente",
                    )
            except (ValueError, TypeError) as exc:
                raise TipoImpuestoLicorInvalidDataError(
                    "anio", message="Año no válido"
                ) from exc

    @staticmethod
    @transaction.atomic
    def create_tarifa_impuesto_licor(
        user: "AbstractUser", serializer
    ) -> Dict[str, Any]:
        """Crear nueva tarifa de impuesto licor."""
        try:
            TarifaImpuestoLicorService.validate_permissions(user, "create")

            TarifaImpuestoLicorService.validate_required_fields_create(
                serializer.initial_data
            )

            data = serializer.initial_data.copy()

            # Validar año
            TarifaImpuestoLicorService.validate_anio_range(data)

            # Validar tarifa
            TarifaImpuestoLicorService.validate_tarifa_value(data)

            # Validar que el tipo de impuesto existe
            tipo_impuesto_id = data.get("impuesto_licor_tipo")
            if tipo_impuesto_id:
                TarifaImpuestoLicorService.validate_tipo_impuesto_exists(
                    int(tipo_impuesto_id)
                )

            # Validar unicidad año + tipo
            TarifaImpuestoLicorService.validate_unique_anio_tipo(data)

            # Actualizar initial_data con datos procesados
            serializer.initial_data = data

            if not serializer.is_valid():
                raise TipoImpuestoLicorValidationError(serializer.errors)

            tarifa_impuesto_licor = serializer.save()

            response_serializer = DianImpuestoLicorTarifaReadSerializer(
                tarifa_impuesto_licor
            )
            response_data = response_serializer.data

            return {
                "message": "Tarifa de impuesto de licor creada exitosamente",
                "data": response_data,
            }

        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorRequiredFieldError,
            TipoImpuestoLicorValidationError,
            TipoImpuestoLicorDuplicateError,
            TipoImpuestoLicorInvalidDataError,
            TipoImpuestoLicorNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorCreateError(str(e)) from e

    @staticmethod
    @transaction.atomic
    def update_tarifa_impuesto_licor(
        user: "AbstractUser", tarifa_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar tarifa de impuesto licor existente."""
        try:
            TarifaImpuestoLicorService.validate_permissions(user, "update")
            TarifaImpuestoLicorService.validate_tarifa_exists(tarifa_id)

            TarifaImpuestoLicorService.validate_required_fields_update(
                serializer.initial_data
            )

            data = serializer.initial_data.copy()

            # Solo se puede modificar tarifa, no año ni impuesto_licor_tipo
            # Eliminar estos campos si vienen en el request
            data.pop("anio", None)
            data.pop("impuesto_licor_tipo", None)

            # Validar tarifa
            TarifaImpuestoLicorService.validate_tarifa_value(data)

            # Actualizar initial_data con datos procesados
            serializer.initial_data = data

            if not serializer.is_valid():
                raise TipoImpuestoLicorValidationError(serializer.errors)

            tarifa_impuesto_licor = serializer.save()

            response_serializer = DianImpuestoLicorTarifaReadSerializer(
                tarifa_impuesto_licor
            )
            response_data = response_serializer.data

            return {
                "message": "Tarifa de impuesto de licor modificada exitosamente",
                "data": response_data,
            }

        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorNotFoundError,
            TipoImpuestoLicorRequiredFieldError,
            TipoImpuestoLicorValidationError,
            TipoImpuestoLicorInvalidDataError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorUpdateError(str(e)) from e

    @staticmethod
    @transaction.atomic
    def delete_tarifa_impuesto_licor(
        user: "AbstractUser", tarifa_id: int
    ) -> Dict[str, Any]:
        """Eliminar tarifa de impuesto licor."""
        try:
            TarifaImpuestoLicorService.validate_permissions(user, "delete")
            TarifaImpuestoLicorService.validate_tarifa_exists(tarifa_id)

            try:
                tarifa_impuesto_licor = DianImpuestoLicorTarifa.objects.get(
                    id=tarifa_id
                )
            except DianImpuestoLicorTarifa.DoesNotExist:
                raise TipoImpuestoLicorNotFoundError()

            # Guardar datos antes de eliminar
            anio = tarifa_impuesto_licor.anio
            tipo_impuesto_id = tarifa_impuesto_licor.impuesto_licor_tipo_id
            tarifa = tarifa_impuesto_licor.tarifa
            created_at = tarifa_impuesto_licor.created_at
            updated_at = tarifa_impuesto_licor.updated_at

            tarifa_impuesto_licor.delete()

            return {
                "message": "Tarifa de impuesto de licor eliminada exitosamente",
                "data": {
                    "id": tarifa_id,
                    "anio": anio,
                    "impuesto_licor_tipo": tipo_impuesto_id,
                    "tarifa": str(tarifa),
                    "created_at": created_at.isoformat() if created_at else None,
                    "updated_at": updated_at.isoformat() if updated_at else None,
                },
            }

        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorDeleteError(str(e)) from e

    @staticmethod
    def get_tarifa_impuesto_licor_by_id(
        user: "AbstractUser", tarifa_id: int
    ) -> DianImpuestoLicorTarifa:
        """Obtener tarifa de impuesto licor por ID."""
        try:
            TarifaImpuestoLicorService.validate_permissions(user, "read")
            TarifaImpuestoLicorService.validate_tarifa_exists(tarifa_id)
            return DianImpuestoLicorTarifa.objects.select_related(
                "impuesto_licor_tipo"
            ).get(id=tarifa_id)
        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorValidationError(str(e)) from e

    @staticmethod
    def delete_all(request):
        """Eliminar todas las tarifas de impuesto licor usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianImpuestoLicorTarifa,
                user=request.user,
                permission_name="inventory.delete_dianimpuestolicortarifa",
                model_name_plural="tarifas de impuesto licor",
                request=request,
            )

            return result

        except Exception as e:
            raise TipoImpuestoLicorDeleteError(
                message=str(e),
                detail="Verifique que no haya tarifas de impuesto licor en uso e intente nuevamente",
            ) from e
