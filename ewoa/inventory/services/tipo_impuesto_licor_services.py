"""
Servicios para el modelo DianTiposImpuestoLicorTipo
"""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_tipo_impuesto_licor import (
    TipoImpuestoLicorCreateError,
    TipoImpuestoLicorDeleteError,
    TipoImpuestoLicorDuplicateError,
    TipoImpuestoLicorInUseError,
    TipoImpuestoLicorNotFoundError,
    TipoImpuestoLicorPermissionError,
    TipoImpuestoLicorRequiredFieldError,
    TipoImpuestoLicorUpdateError,
    TipoImpuestoLicorValidationError,
)
from ewoa.inventory.models.tasa_impuestos import DianTiposImpuestoLicorTipo
from ewoa.inventory.serializers.tasa_impuestos import (
    DianTiposImpuestoLicorTipoSerializer,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class TipoImpuestoLicorService:
    """Servicio para manejar la lógica de negocio de DianTiposImpuestoLicorTipo"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise TipoImpuestoLicorPermissionError()

        permission_map = {
            "create": "inventory.add_diantiposimpuestolicortipo",
            "read": "inventory.view_diantiposimpuestolicortipo",
            "update": "inventory.change_diantiposimpuestolicortipo",
            "delete": "inventory.delete_diantiposimpuestolicortipo",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TipoImpuestoLicorPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        descripcion = data.get("descripcion")
        if not descripcion or (
            isinstance(descripcion, str) and descripcion.strip() == ""
        ):
            raise TipoImpuestoLicorRequiredFieldError("descripcion")

    @staticmethod
    def validate_business_rules(data: Dict[str, Any]) -> None:
        """Validar reglas de negocio"""
        descripcion = data.get("descripcion", "")
        if descripcion:
            # Truncar descripción si excede el máximo permitido
            max_length = 250  # Según el modelo DescripcionCreateUpdateMixin
            if len(descripcion) > max_length:
                data["descripcion"] = descripcion[:max_length]

    @staticmethod
    def validate_tipo_exists(tipo_id: int) -> None:
        """Validar que el tipo de impuesto licor existe."""
        if not DianTiposImpuestoLicorTipo.objects.filter(id=tipo_id).exists():
            raise TipoImpuestoLicorNotFoundError()

    @staticmethod
    def validate_unique_description(
        data: Dict[str, Any], exclude_id: int = None
    ) -> None:
        """Validar que la descripción sea única"""
        descripcion = data.get("descripcion")
        if descripcion:
            queryset = DianTiposImpuestoLicorTipo.objects.filter(
                descripcion__iexact=descripcion.strip()
            )
            if exclude_id:
                queryset = queryset.exclude(id=exclude_id)
            if queryset.exists():
                raise TipoImpuestoLicorDuplicateError(
                    "descripcion", message="Tipo de impuesto existente"
                )

    @staticmethod
    @transaction.atomic
    def create_tipo_impuesto_licor(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crear nuevo tipo de impuesto licor."""
        try:
            TipoImpuestoLicorService.validate_permissions(user, "create")

            TipoImpuestoLicorService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data.copy()
            TipoImpuestoLicorService.validate_business_rules(data)
            TipoImpuestoLicorService.validate_unique_description(data)

            # Actualizar initial_data con datos procesados
            serializer.initial_data = data

            if not serializer.is_valid():
                raise TipoImpuestoLicorValidationError(serializer.errors)

            tipo_impuesto_licor = serializer.save()

            response_serializer = DianTiposImpuestoLicorTipoSerializer(
                tipo_impuesto_licor
            )
            response_data = response_serializer.data

            return {
                "message": "Tipo de impuesto de licor creado exitosamente",
                "data": response_data,
            }

        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorRequiredFieldError,
            TipoImpuestoLicorValidationError,
            TipoImpuestoLicorDuplicateError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorCreateError(str(e)) from e

    @staticmethod
    @transaction.atomic
    def update_tipo_impuesto_licor(
        user: "AbstractUser", tipo_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar tipo de impuesto licor existente."""
        try:
            TipoImpuestoLicorService.validate_permissions(user, "update")
            TipoImpuestoLicorService.validate_tipo_exists(tipo_id)

            TipoImpuestoLicorService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data.copy()
            TipoImpuestoLicorService.validate_business_rules(data)
            TipoImpuestoLicorService.validate_unique_description(
                data, exclude_id=tipo_id
            )

            # Actualizar initial_data con datos procesados
            serializer.initial_data = data

            if not serializer.is_valid():
                raise TipoImpuestoLicorValidationError(serializer.errors)

            tipo_impuesto_licor = serializer.save()

            response_serializer = DianTiposImpuestoLicorTipoSerializer(
                tipo_impuesto_licor
            )
            response_data = response_serializer.data

            return {
                "message": "Tipo de impuesto de licor modificado exitosamente",
                "data": response_data,
            }

        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorNotFoundError,
            TipoImpuestoLicorRequiredFieldError,
            TipoImpuestoLicorValidationError,
            TipoImpuestoLicorDuplicateError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorUpdateError(str(e)) from e

    @staticmethod
    @transaction.atomic
    def delete_tipo_impuesto_licor(
        user: "AbstractUser", tipo_id: int
    ) -> Dict[str, Any]:
        """Eliminar tipo de impuesto licor."""
        try:
            TipoImpuestoLicorService.validate_permissions(user, "delete")
            TipoImpuestoLicorService.validate_tipo_exists(tipo_id)

            tipo_impuesto_licor = DianTiposImpuestoLicorTipo.objects.get(id=tipo_id)

            # Verificar si está en uso (productos)
            if (
                hasattr(tipo_impuesto_licor, "producto_tipo_impuesto_licor")
                and tipo_impuesto_licor.producto_tipo_impuesto_licor.exists()
            ):
                raise TipoImpuestoLicorInUseError()

            # Verificar si está en uso (pap productos)
            if (
                hasattr(tipo_impuesto_licor, "pap_producto_tipo_impuesto_licor")
                and tipo_impuesto_licor.pap_producto_tipo_impuesto_licor.exists()
            ):
                raise TipoImpuestoLicorInUseError()

            # Verificar si está en uso (tarifas de impuesto licor)
            if (
                hasattr(
                    tipo_impuesto_licor,
                    "impuesto_licor_tarifa_impuesto_licor_tipo",
                )
                and tipo_impuesto_licor.impuesto_licor_tarifa_impuesto_licor_tipo.exists()
            ):
                raise TipoImpuestoLicorInUseError()

            descripcion = tipo_impuesto_licor.descripcion
            created_at = tipo_impuesto_licor.created_at
            updated_at = tipo_impuesto_licor.updated_at

            tipo_impuesto_licor.delete()

            return {
                "message": "Tipo de impuesto de licor eliminado exitosamente",
                "data": {
                    "id": tipo_id,
                    "descripcion": descripcion,
                    "created_at": created_at.isoformat() if created_at else None,
                    "updated_at": updated_at.isoformat() if updated_at else None,
                },
            }

        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorNotFoundError,
            TipoImpuestoLicorInUseError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorDeleteError(str(e)) from e

    @staticmethod
    def get_tipo_impuesto_licor_by_id(
        user: "AbstractUser", tipo_id: int
    ) -> DianTiposImpuestoLicorTipo:
        """Obtener tipo de impuesto licor por ID."""
        try:
            TipoImpuestoLicorService.validate_permissions(user, "read")
            TipoImpuestoLicorService.validate_tipo_exists(tipo_id)
            return DianTiposImpuestoLicorTipo.objects.get(id=tipo_id)
        except (
            TipoImpuestoLicorPermissionError,
            TipoImpuestoLicorNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoImpuestoLicorValidationError(str(e)) from e

    @staticmethod
    def delete_all(request):
        """Eliminar todos los tipos de impuesto licor usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=DianTiposImpuestoLicorTipo,
                user=request.user,
                permission_name="inventory.delete_diantiposimpuestolicortipo",
                model_name_plural="tipos de impuesto licor",
                request=request,
            )

            return result

        except Exception as e:
            raise TipoImpuestoLicorDeleteError(
                message=str(e),
                detail="Verifique que no haya tipos de impuesto licor en uso e intente nuevamente",
            )
