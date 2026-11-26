"""
Servicios para el modelo Vendedor
"""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model

from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_vendedor import (
    VendedorAlreadyExistsError,
    VendedorCreateError,
    VendedorDeleteError,
    VendedorInUseError,
    VendedorNotFoundError,
    VendedorPermissionError,
    VendedorRequiredFieldError,
    VendedorUpdateError,
    VendedorValidationError,
)
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.serializers.vendedor import VendedorSerializer

User = get_user_model()


class VendedorService:
    """Servicio para manejar la lógica de negocio de Vendedor"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise VendedorPermissionError()

        permission_map = {
            "create": "common.add_vendedores",
            "read": "common.view_vendedores",
            "update": "common.change_vendedores",
            "delete": "common.delete_vendedores",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise VendedorPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        required_fields = ["nombre", "activo"]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise VendedorRequiredFieldError(field)

    @staticmethod
    def validate_unique_nombre(nombre: str, exclude_id: int = None) -> None:
        """Validar que el nombre sea único"""
        queryset = Vendedores.objects.filter(nombre__iexact=nombre)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise VendedorAlreadyExistsError(nombre=nombre)

    @staticmethod
    def create_vendedor(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nuevo vendedor usando serializer pero manteniendo validaciones personalizadas"""
        try:
            VendedorService.validate_permissions(user, "create")

            VendedorService.validate_required_fields(serializer.initial_data)

            nombre = serializer.initial_data.get("nombre")

            VendedorService.validate_unique_nombre(nombre)

            if not serializer.is_valid():
                raise VendedorValidationError(serializer.errors)

            vendedor = serializer.save()

            response_serializer = VendedorSerializer(vendedor)

            return {
                "message": "Vendedor creado exitosamente",
                "data": response_serializer.data,
            }

        except (
            VendedorPermissionError,
            VendedorRequiredFieldError,
            VendedorAlreadyExistsError,
            VendedorValidationError,
        ):
            raise
        except Exception as e:
            raise VendedorCreateError(str(e))

    @staticmethod
    def update_vendedor(
        user: "AbstractUser", vendedor: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar vendedor existente usando serializer pero manteniendo validaciones personalizadas"""
        try:
            VendedorService.validate_permissions(user, "update")

            # El serializer ya viene con la instancia desde el view
            if not hasattr(serializer, "instance") or serializer.instance is None:
                raise VendedorNotFoundError(vendedor)

            nombre = serializer.initial_data.get("nombre")
            if nombre:
                VendedorService.validate_unique_nombre(
                    nombre, exclude_id=serializer.instance.id
                )

            if not serializer.is_valid():
                raise VendedorValidationError(serializer.errors)

            vendedor_obj = serializer.save()

            response_serializer = VendedorSerializer(vendedor_obj)

            return {
                "message": "Vendedor modificado exitosamente",
                "data": response_serializer.data,
            }

        except (
            VendedorPermissionError,
            VendedorAlreadyExistsError,
            VendedorNotFoundError,
            VendedorValidationError,
        ):
            raise
        except Exception as e:
            raise VendedorUpdateError(
                mensaje=str(e),
                solucion="Verificar nuevamente los datos e intente nuevamente",
            )

    @staticmethod
    def delete_vendedor(user: "AbstractUser", vendedor: int) -> Dict[str, Any]:
        """Eliminar vendedor"""
        try:
            VendedorService.validate_permissions(user, "delete")

            try:
                vendedor = Vendedores.objects.get(id=vendedor)
            except Vendedores.DoesNotExist:
                raise VendedorNotFoundError(vendedor)

            # Verificar si está en uso (documentos)
            if (
                hasattr(vendedor, "vendedores_documentos")
                and vendedor.vendedores_documentos.exists()
            ):
                raise VendedorInUseError()

            if (
                hasattr(vendedor, "vendedores_terceros")
                and vendedor.vendedores_terceros.exists()
            ):
                raise VendedorInUseError()

            vendedor_data = {
                "id": vendedor.id,
                "nombre": vendedor.nombre,
            }

            vendedor.delete()

            return {
                "message": "Vendedor eliminado exitosamente",
                "data": vendedor_data,
            }

        except (
            VendedorPermissionError,
            VendedorNotFoundError,
            VendedorInUseError,
        ):
            raise
        except Exception as e:
            raise VendedorDeleteError(
                mensaje=str(e),
                solucion="Verifique los datos e intente nuevamente",
            )

    @staticmethod
    def get_vendedor_by_id(user: "AbstractUser", vendedor: int) -> Dict[str, Any]:
        """Obtener vendedor por ID"""
        try:
            VendedorService.validate_permissions(user, "read")

            try:
                vendedor = Vendedores.objects.get(id=vendedor)
            except Vendedores.DoesNotExist:
                raise VendedorNotFoundError(vendedor)

            serializer = VendedorSerializer(vendedor)

            return {
                "message": "Información de vendedor",
                "data": serializer.data,
            }

        except (
            VendedorPermissionError,
            VendedorNotFoundError,
        ):
            raise
        except Exception as e:
            raise VendedorValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos los vendedores usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Vendedores,
                user=request.user,
                permission_name="common.delete_vendedores",
                model_name_plural="vendedores",
                request=request,
            )

            return result

        except Exception as e:
            raise VendedorDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya vendedores en uso e intente nuevamente",
            )
