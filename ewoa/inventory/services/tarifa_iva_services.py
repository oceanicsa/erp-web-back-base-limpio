"""Servicios para TasaDeImpuestos."""

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_tarifa_iva import (
    TasaImpuestoCreateError,
    TasaImpuestoDeleteError,
    TasaImpuestoDuplicateError,
    TasaImpuestoInUseError,
    TasaImpuestoNotFoundError,
    TasaImpuestoPermissionError,
    TasaImpuestoRequiredFieldError,
    TasaImpuestoUpdateError,
    TasaImpuestoValidationError,
)
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.serializers.tasa_impuestos import DianTarifaIvaSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class TasaImpuestoService:
    """Servicio para manejar la lógica de negocio de TasaDeImpuestos."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise TasaImpuestoPermissionError()

        permission_map = {
            "create": "inventory.add_diantarifaiva",
            "read": "inventory.view_diantarifaiva",
            "update": "inventory.change_diantarifaiva",
            "delete": "inventory.delete_diantarifaiva",
        }

        permission = permission_map.get(action)
        if not permission:
            raise TasaImpuestoValidationError(f"La acción '{action}' no es válida.")

        if permission and not user.has_perm(permission):
            raise TasaImpuestoPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos."""
        required_fields = ["descripcion", "porcentaje"]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise TasaImpuestoRequiredFieldError(field)

    @staticmethod
    def validate_porcentaje_rules(data: Dict[str, Any]) -> None:
        """Validar reglas específicas del porcentaje."""
        porcentaje = data.get("porcentaje")
        exento = data.get("exento", False)
        excluido = data.get("excluido", False)

        if porcentaje is not None:
            try:
                porcentaje_decimal = Decimal(str(porcentaje))
                if porcentaje_decimal < 0 or porcentaje_decimal > 100:
                    raise TasaImpuestoValidationError(
                        "El porcentaje debe estar en el rango 0-100"
                    )

                if porcentaje_decimal == 0:
                    if exento and excluido:
                        raise TasaImpuestoValidationError(
                            "Para porcentaje 0: solo puede ser exento O excluido, no ambos"
                        )
                else:
                    if exento or excluido:
                        raise TasaImpuestoValidationError(
                            "Exento y excluido solo aplicables cuando porcentaje es 0"
                        )

            except (ValueError, TypeError):
                raise TasaImpuestoValidationError(
                    "El porcentaje debe ser un número válido"
                )

    @staticmethod
    def validate_unique_porcentaje(
        data: Dict[str, Any], exclude_id: int = None
    ) -> None:
        """Validar unicidad de porcentaje según reglas de negocio."""
        porcentaje = data.get("porcentaje")
        exento = data.get("exento", False)
        excluido = data.get("excluido", False)

        if porcentaje is None:
            return

        try:
            porcentaje_decimal = Decimal(str(porcentaje))
        except (ValueError, TypeError):
            return

        if porcentaje_decimal > 0:
            queryset = DianTarifaIva.objects.filter(porcentaje=porcentaje_decimal)
            if exclude_id:
                queryset = queryset.exclude(id=exclude_id)

            if queryset.exists():
                raise TasaImpuestoDuplicateError("porcentaje")

        elif porcentaje_decimal == 0:
            if exento:
                queryset = DianTarifaIva.objects.filter(porcentaje=0, exento=True)
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)

                if queryset.exists():
                    raise TasaImpuestoDuplicateError("porcentaje")

            elif excluido:
                queryset = DianTarifaIva.objects.filter(porcentaje=0, excluido=True)
                if exclude_id:
                    queryset = queryset.exclude(id=exclude_id)

                if queryset.exists():
                    raise TasaImpuestoDuplicateError("porcentaje")

    @staticmethod
    def validate_tasa_exists(tasa_id: int) -> None:
        """Validar que la tarifa IVA existe."""
        if not DianTarifaIva.objects.filter(id=tasa_id).exists():
            raise TasaImpuestoNotFoundError()

    @staticmethod
    def create_tasa_impuesto(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nueva tarifa IVA."""
        try:
            TasaImpuestoService.validate_permissions(user, "create")

            TasaImpuestoService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            TasaImpuestoService.validate_porcentaje_rules(data)
            TasaImpuestoService.validate_unique_porcentaje(data)

            if not serializer.is_valid():
                raise TasaImpuestoValidationError(serializer.errors)

            tasa_impuesto = serializer.save()

            response_serializer = DianTarifaIvaSerializer(tasa_impuesto)
            response_data = response_serializer.data

            return {"message": "Tarifa IVA creada exitosamente", "data": response_data}

        except (
            TasaImpuestoPermissionError,
            TasaImpuestoRequiredFieldError,
            TasaImpuestoValidationError,
            TasaImpuestoDuplicateError,
        ):
            raise
        except Exception as e:
            raise TasaImpuestoCreateError(str(e))

    @staticmethod
    def update_tasa_impuesto(
        user: "AbstractUser", tasa_id: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar tarifa IVA existente."""
        try:
            TasaImpuestoService.validate_permissions(user, "update")

            TasaImpuestoService.validate_tasa_exists(tasa_id)

            TasaImpuestoService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            TasaImpuestoService.validate_porcentaje_rules(data)
            TasaImpuestoService.validate_unique_porcentaje(data, exclude_id=tasa_id)

            if not serializer.is_valid():
                raise TasaImpuestoValidationError(serializer.errors)

            tasa_impuesto = serializer.save()

            response_serializer = DianTarifaIvaSerializer(tasa_impuesto)
            response_data = response_serializer.data

            return {
                "message": "Tarifa IVA modificada exitosamente",
                "data": response_data,
            }

        except (
            TasaImpuestoPermissionError,
            TasaImpuestoNotFoundError,
            TasaImpuestoRequiredFieldError,
            TasaImpuestoValidationError,
            TasaImpuestoDuplicateError,
        ):
            raise
        except Exception as e:
            raise TasaImpuestoUpdateError(str(e))

    @staticmethod
    def delete_tasa_impuesto(user: "AbstractUser", tasa_id: int) -> Dict[str, Any]:
        """Eliminar tarifa IVA."""
        try:
            TasaImpuestoService.validate_permissions(user, "delete")

            TasaImpuestoService.validate_tasa_exists(tasa_id)

            tasa_impuesto = DianTarifaIva.objects.get(id=tasa_id)

            # Verificar si está en uso (productos)
            if (
                hasattr(tasa_impuesto, "producto_tarifa_iva")
                and tasa_impuesto.producto_tarifa_iva.exists()
            ):
                raise TasaImpuestoInUseError()

            # Verificar si está en uso (pap productos)
            if (
                hasattr(tasa_impuesto, "pap_producto_tarifa_iva")
                and tasa_impuesto.pap_producto_tarifa_iva.exists()
            ):
                raise TasaImpuestoInUseError()

            with transaction.atomic():
                tasa_impuesto.delete()

                return {
                    "message": "Tarifa IVA eliminada exitosamente",
                    "data": {
                        "id": tasa_id,
                    },
                }

        except (
            TasaImpuestoPermissionError,
            TasaImpuestoNotFoundError,
            TasaImpuestoInUseError,
        ):
            raise
        except Exception as e:
            raise TasaImpuestoDeleteError(str(e))

    @staticmethod
    def get_tasa_impuesto_by_id(user: "AbstractUser", tasa_id: int) -> DianTarifaIva:
        """Obtener tarifa IVA por ID."""
        try:
            TasaImpuestoService.validate_permissions(user, "read")

            TasaImpuestoService.validate_tasa_exists(tasa_id)

            return DianTarifaIva.objects.get(id=tasa_id)

        except (TasaImpuestoPermissionError, TasaImpuestoNotFoundError):
            raise
        except Exception as e:
            raise TasaImpuestoValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos las tarifas IVA usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianTarifaIva,
                user=request.user,
                permission_name="inventory.delete_diantarifaiva",
                model_name_plural="tarifas IVA",
                request=request,
            )

            return result

        except Exception as e:
            raise TasaImpuestoDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tarifas IVA en uso e intente nuevamente",
            )
