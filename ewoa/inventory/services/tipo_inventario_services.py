"""
Servicios para el modelo TipoDeInventario
"""

from typing import TYPE_CHECKING, Any, Dict

from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.errors.errores_tipo_inventario import (
    TipoInventarioAlreadyExistsError,
    TipoInventarioCreateError,
    TipoInventarioDeleteError,
    TipoInventarioInUseError,
    TipoInventarioNotFoundError,
    TipoInventarioPermissionError,
    TipoInventarioRequiredFieldError,
    TipoInventarioUpdateError,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.serializers.tipo_inventario import TipoDeInventarioSerializer


class TipoInventarioService:
    """Servicio para manejar la lógica de negocio de TipoDeInventario"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise TipoInventarioPermissionError()

        permission_map = {
            "create": "inventory.add_tipodeinventario",
            "read": "inventory.view_tipodeinventario",
            "update": "inventory.change_tipodeinventario",
            "delete": "inventory.delete_tipodeinventario",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TipoInventarioPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        descripcion = data.get("descripcion")

        if not descripcion:
            raise TipoInventarioRequiredFieldError(campo="descripcion")

    @staticmethod
    def validate_concepto_compra(data: Dict[str, Any]) -> None:
        """Validar concepto_compra cuando viene en el payload."""
        if "concepto_compra" not in data:
            return
        try:
            valor = int(data["concepto_compra"])
        except (TypeError, ValueError) as exc:
            raise TipoInventarioCreateError(
                campo="concepto_compra",
                mensaje="El concepto de compra no es válido.",
                solucion=(
                    "Use 0=Ninguno, 1=Compras, 2=Servicios, 3=Honorarios "
                    "o 4=Arrendamientos."
                ),
            ) from exc
        if valor not in ConceptoCompraChoices.values:
            raise TipoInventarioCreateError(
                campo="concepto_compra",
                mensaje="El concepto de compra no es válido.",
                solucion=(
                    "Use 0=Ninguno, 1=Compras, 2=Servicios, 3=Honorarios "
                    "o 4=Arrendamientos."
                ),
            )

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar que la descripción sea única"""
        queryset = TipoDeInventario.objects.filter(descripcion__iexact=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise TipoInventarioAlreadyExistsError(descripcion=descripcion)

    @staticmethod
    def create_tipo_inventario(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nuevo tipo de inventario usando serializer pero manteniendo validaciones personalizadas"""
        try:
            TipoInventarioService.validate_permissions(user, "create")

            TipoInventarioService.validate_required_fields(serializer.initial_data)
            TipoInventarioService.validate_concepto_compra(serializer.initial_data)

            descripcion = serializer.initial_data.get("descripcion", "").strip()
            TipoInventarioService.validate_unique_description(descripcion)

            if not serializer.is_valid():
                raise TipoInventarioCreateError(mensaje=str(serializer.errors))

            tipo_inventario = serializer.save()

            response_serializer = TipoDeInventarioSerializer(tipo_inventario)

            return {
                "message": "Tipo de inventario creado exitosamente",
                "data": response_serializer.data,
            }

        except (
            TipoInventarioPermissionError,
            TipoInventarioRequiredFieldError,
            TipoInventarioAlreadyExistsError,
            TipoInventarioCreateError,
        ):
            raise
        except Exception as e:
            raise TipoInventarioCreateError(str(e))

    @staticmethod
    def update_tipo_inventario(
        user: "AbstractUser", tipo_inventario_id: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar tipo de inventario existente usando serializer pero manteniendo validaciones personalizadas"""
        try:
            TipoInventarioService.validate_permissions(user, "update")

            try:
                tipo_inventario = TipoDeInventario.objects.get(id=tipo_inventario_id)
            except TipoDeInventario.DoesNotExist:
                raise TipoInventarioNotFoundError()

            TipoInventarioService.validate_required_fields(serializer.initial_data)
            TipoInventarioService.validate_concepto_compra(serializer.initial_data)

            descripcion = serializer.initial_data.get("descripcion", "").strip()
            if descripcion and descripcion != tipo_inventario.descripcion:
                TipoInventarioService.validate_unique_description(
                    descripcion, exclude_id=tipo_inventario_id
                )

            if not serializer.is_valid():
                raise TipoInventarioCreateError(mensaje=str(serializer.errors))

            tipo_inventario = serializer.save()

            response_serializer = TipoDeInventarioSerializer(tipo_inventario)

            return {
                "message": "Tipo de inventario modificado exitosamente",
                "data": response_serializer.data,
            }

        except (
            TipoInventarioPermissionError,
            TipoInventarioRequiredFieldError,
            TipoInventarioNotFoundError,
            TipoInventarioAlreadyExistsError,
            TipoInventarioUpdateError,
        ):
            raise
        except Exception as e:
            raise TipoInventarioUpdateError(str(e))

    @staticmethod
    def delete_tipo_inventario(
        user: "AbstractUser", tipo_inventario_id: int
    ) -> Dict[str, Any]:
        """Eliminar tipo de inventario"""
        try:
            TipoInventarioService.validate_permissions(user, "delete")

            try:
                tipo_inventario = TipoDeInventario.objects.get(id=tipo_inventario_id)
            except TipoDeInventario.DoesNotExist:
                raise TipoInventarioNotFoundError()

            # Verificar si está en uso (parametrización contable)
            if (
                hasattr(tipo_inventario, "cuentas_contables")
                and tipo_inventario.cuentas_contables.exists()
            ):
                raise TipoInventarioInUseError()

            # Verificar si está en uso (productos)
            if (
                hasattr(tipo_inventario, "producto_tipo_inventario")
                and tipo_inventario.producto_tipo_inventario.exists()
            ):
                raise TipoInventarioInUseError()

            # Verificar si está en uso (pap productos)
            if (
                hasattr(tipo_inventario, "pap_producto_tipo_inventario")
                and tipo_inventario.pap_producto_tipo_inventario.exists()
            ):
                raise TipoInventarioInUseError()

            tipo_inventario_data = {
                "id": tipo_inventario.id,
                "descripcion": tipo_inventario.descripcion,
            }

            tipo_inventario.delete()

            return {
                "message": "Tipo de inventario eliminado exitosamente",
                "data": tipo_inventario_data,
            }

        except (
            TipoInventarioPermissionError,
            TipoInventarioNotFoundError,
            TipoInventarioInUseError,
        ):
            raise
        except Exception as e:
            raise TipoInventarioDeleteError(str(e))

    @staticmethod
    def get_tipo_inventario_by_id(
        user: "AbstractUser", tipo_inventario_id: int
    ) -> Dict[str, Any]:
        """Obtener un tipo de inventario por ID"""
        try:
            TipoInventarioService.validate_permissions(user, "read")

            try:
                tipo_inventario = TipoDeInventario.objects.get(id=tipo_inventario_id)
            except TipoDeInventario.DoesNotExist:
                raise TipoInventarioNotFoundError()

            serializer = TipoDeInventarioSerializer(tipo_inventario)

            return {
                "message": "Información de tipo de inventario",
                "data": serializer.data,
            }

        except (
            TipoInventarioPermissionError,
            TipoInventarioNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoInventarioCreateError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos los tipos de inventario usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=TipoDeInventario,
                user=request.user,
                permission_name="inventory.delete_tipodeinventario",
                model_name_plural="tipos de inventario",
                request=request,
            )

            return result

        except Exception as e:
            raise TipoInventarioDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tipos de inventario en uso e intente nuevamente",
            )
