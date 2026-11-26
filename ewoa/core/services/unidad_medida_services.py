"""
Servicios para el modelo UnidadDeMedida
"""

from typing import TYPE_CHECKING, Any, Dict, List

from rest_framework import status
from rest_framework.response import Response

from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.core.errors.errores_unidad_medida import (
    UnidadMedidaAlreadyExistsError,
    UnidadMedidaCreateError,
    UnidadMedidaDeleteError,
    UnidadMedidaInUseError,
    UnidadMedidaNotFoundError,
    UnidadMedidaPermissionError,
    UnidadMedidaRequiredFieldError,
    UnidadMedidaUpdateError,
    UnidadMedidaValidationError,
)
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.serializers.unidad_medida import UnidadDeMedidaSerializer


class UnidadMedidaService:
    """Servicio para manejar la lógica de negocio de UnidadDeMedida"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise UnidadMedidaPermissionError()

        permission_map = {
            "create": "core.add_unidaddemedida",
            "read": "core.view_unidaddemedida",
            "update": "core.change_unidaddemedida",
            "delete": "core.delete_unidaddemedida",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise UnidadMedidaPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        codigo = data.get("codigo")
        descripcion = data.get("descripcion")

        if not codigo or not descripcion:
            missing_fields = []
            if not codigo:
                missing_fields.append("codigo")
            if not descripcion:
                missing_fields.append("descripcion")
            raise UnidadMedidaRequiredFieldError(campo=", ".join(missing_fields))

    @staticmethod
    def validate_unique_code(codigo: str, exclude_id: int = None) -> None:
        """Validar que el código sea único"""
        queryset = UnidadDeMedida.objects.filter(codigo=codigo)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise UnidadMedidaAlreadyExistsError(codigo=codigo)

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar que la descripción sea única"""
        queryset = UnidadDeMedida.objects.filter(descripcion=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise UnidadMedidaAlreadyExistsError(descripcion=descripcion)

    @staticmethod
    def create_unidad_medida(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crear nueva unidad de medida"""
        try:
            # Validar permisos
            UnidadMedidaService.validate_permissions(user, "create")

            data = serializer.initial_data

            # Validar campos requeridos
            UnidadMedidaService.validate_required_fields(data)

            # Validar unicidad del código y descripción
            UnidadMedidaService.validate_unique_code(data["codigo"])
            UnidadMedidaService.validate_unique_description(data["descripcion"])

            # Crear el registro usando el serializer
            serializer.is_valid(raise_exception=True)
            unidad_medida = serializer.save()

            # Usar serializer para la respuesta
            response_serializer = UnidadDeMedidaSerializer(unidad_medida)

            return {
                "message": "Unidad de Medida creada exitosamente",
                "data": response_serializer.data,
            }

        except (
            UnidadMedidaPermissionError,
            UnidadMedidaRequiredFieldError,
            UnidadMedidaAlreadyExistsError,
        ):
            raise
        except Exception as e:
            raise UnidadMedidaCreateError(mensaje=str(e))

    @staticmethod
    def update_unidad_medida(
        user: "AbstractUser", unidad_medida_id: int, serializer
    ) -> Dict[str, Any]:
        """Actualizar unidad de medida existente"""
        try:
            # Validar permisos
            UnidadMedidaService.validate_permissions(user, "update")

            data = serializer.initial_data

            # Validar campos requeridos
            UnidadMedidaService.validate_required_fields(data)

            # Verificar que la unidad de medida existe
            try:
                unidad_medida = UnidadDeMedida.objects.get(id=unidad_medida_id)
            except UnidadDeMedida.DoesNotExist:
                raise UnidadMedidaNotFoundError(unidad_medida_id)

            # Validar unicidad del código y descripción (excluyendo el registro actual)
            codigo = data.get("codigo")
            descripcion = data.get("descripcion")

            if codigo and codigo != unidad_medida.codigo:
                UnidadMedidaService.validate_unique_code(
                    codigo, exclude_id=unidad_medida_id
                )

            if descripcion and descripcion != unidad_medida.descripcion:
                UnidadMedidaService.validate_unique_description(
                    descripcion, exclude_id=unidad_medida_id
                )

            # Actualizar el registro usando el serializer
            serializer.is_valid(raise_exception=True)
            unidad_medida = serializer.save()

            # Usar serializer para la respuesta
            response_serializer = UnidadDeMedidaSerializer(unidad_medida)

            return {
                "message": "Unidad de Medida modificada exitosamente",
                "data": response_serializer.data,
            }

        except (
            UnidadMedidaPermissionError,
            UnidadMedidaRequiredFieldError,
            UnidadMedidaNotFoundError,
            UnidadMedidaAlreadyExistsError,
        ):
            raise
        except Exception as e:
            raise UnidadMedidaUpdateError(mensaje=str(e))

    @staticmethod
    def delete_unidad_medida(
        user: "AbstractUser", unidad_medida_id: int
    ) -> Dict[str, Any]:
        """Eliminar unidad de medida"""
        try:
            # Validar permisos
            UnidadMedidaService.validate_permissions(user, "delete")

            # Verificar que la unidad de medida existe
            try:
                unidad_medida = UnidadDeMedida.objects.get(id=unidad_medida_id)
            except UnidadDeMedida.DoesNotExist:
                raise UnidadMedidaNotFoundError(unidad_medida_id)

            # Verificar si está en uso (productos)
            if (
                hasattr(unidad_medida, "producto_unidad_medida")
                and unidad_medida.producto_unidad_medida.exists()
            ):
                raise UnidadMedidaInUseError()

            # Verificar si está en uso (pap productos)
            if (
                hasattr(unidad_medida, "pap_producto_unidad_medida")
                and unidad_medida.pap_producto_unidad_medida.exists()
            ):
                raise UnidadMedidaInUseError()

            unidad_medida_data = {
                "id": unidad_medida.id,
                "codigo": unidad_medida.codigo,
                "descripcion": unidad_medida.descripcion,
            }

            unidad_medida.delete()

            return {
                "message": "Unidad de Medida eliminada exitosamente",
                "data": unidad_medida_data,
            }

        except (
            UnidadMedidaPermissionError,
            UnidadMedidaNotFoundError,
            UnidadMedidaInUseError,
        ):
            raise
        except Exception as e:
            raise UnidadMedidaDeleteError(str(e))

    @staticmethod
    def get_unidad_medida_by_id(
        user: "AbstractUser", unidad_medida_id: int
    ) -> Dict[str, Any]:
        """Obtener una unidad de medida por ID"""
        try:
            UnidadMedidaService.validate_permissions(user, "read")

            try:
                unidad_medida = UnidadDeMedida.objects.get(id=unidad_medida_id)
            except UnidadDeMedida.DoesNotExist:
                raise UnidadMedidaNotFoundError(unidad_medida_id)

            serializer = UnidadDeMedidaSerializer(unidad_medida)

            return {
                "message": "Información de unidad de medida",
                "data": serializer.data,
            }

        except (
            UnidadMedidaPermissionError,
            UnidadMedidaNotFoundError,
        ):
            raise
        except Exception as e:
            raise UnidadMedidaValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todas las unidades de medida usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=UnidadDeMedida,
                user=request.user,
                permission_name="core.delete_unidaddemedida",
                model_name_plural="unidades de medida",
                request=request,
            )

            return result

        except Exception as e:
            raise UnidadMedidaDeleteError(str(e))
