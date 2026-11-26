"""Servicios para Bodega."""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_bodega import (
    BodegaCentroCostoNotFoundError,
    BodegaCiudadNotFoundError,
    BodegaCreateError,
    BodegaDeleteError,
    BodegaDuplicateError,
    BodegaInUseError,
    BodegaNotFoundError,
    BodegaPermissionError,
    BodegaRequiredFieldError,
    BodegaUpdateError,
    BodegaValidationError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import DocumentoItem, SaldoProducto
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tipo_documento import TipoDocumentoConsecutivo
from ewoa.inventory.serializers.bodega import BodegaSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class BodegaService:
    """Servicio para manejar la lógica de negocio de Bodega."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise BodegaPermissionError()

        permission_map = {
            "create": "inventory.add_bodega",
            "read": "inventory.view_bodega",
            "update": "inventory.change_bodega",
            "delete": "inventory.delete_bodega",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise BodegaPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos al crear o reemplazar (PUT completo)."""
        required_fields = [
            "descripcion",
            "prefijo",
            "maneja_existencias",
            "activo",
        ]

        for field in required_fields:
            if field not in data or data[field] is None or data[field] == "":
                raise BodegaRequiredFieldError(field)

    @staticmethod
    def validate_required_fields_update(data: Dict[str, Any]) -> None:
        """Validar solo los campos enviados en PATCH/actualización parcial."""
        required_fields = [
            "descripcion",
            "prefijo",
            "maneja_existencias",
            "activo",
        ]

        for field in required_fields:
            if field in data and (data[field] is None or data[field] == ""):
                raise BodegaRequiredFieldError(field)

    @staticmethod
    def validate_descripcion_length(data: Dict[str, Any]) -> str | None:
        """
        Validar longitud de la descripción (máximo 250 caracteres).
        Retorna la descripción truncada si es necesario, o None si no hay cambios.
        """
        descripcion = data.get("descripcion")
        if descripcion and len(descripcion) > 250:
            return descripcion[:250]
        return None

    @staticmethod
    def validate_prefijo_length(data: Dict[str, Any]) -> str | None:
        """
        Validar longitud del prefijo (máximo 5 caracteres).
        Retorna el prefijo truncado si es necesario, o None si no hay cambios.
        """
        prefijo = data.get("prefijo")
        if prefijo and len(prefijo) > 5:
            return prefijo[:5]
        return None

    @staticmethod
    def validate_direccion_length(data: Dict[str, Any]) -> str | None:
        """
        Validar longitud de la dirección (máximo 250 caracteres).
        Retorna la dirección truncada si es necesario, o None si no hay cambios.
        """
        direccion = data.get("direccion")
        if direccion and len(direccion) > 250:
            return direccion[:250]
        return None

    @staticmethod
    def validate_telefono_length(data: Dict[str, Any]) -> str | None:
        """
        Validar longitud del teléfono (máximo 100 caracteres).
        Retorna el teléfono truncado si es necesario, o None si no hay cambios.
        """
        telefono = data.get("telefono")
        if telefono and len(telefono) > 100:
            return telefono[:100]
        return None

    @staticmethod
    def validate_centro_costo_exists(centro_costo: int) -> None:
        """Validar que el centro de costo existe."""
        from ewoa.common.models.centro_costo import CentroDeCosto

        if not CentroDeCosto.objects.filter(id=centro_costo).exists():
            raise BodegaCentroCostoNotFoundError()

    @staticmethod
    def validate_ciudad_exists(ciudad: int) -> None:
        """Validar que la ciudad existe."""
        from ewoa.common.models.pais import Ciudad

        if not Ciudad.objects.filter(id=ciudad).exists():
            raise BodegaCiudadNotFoundError()

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar unicidad de descripción."""
        if not descripcion:
            return

        queryset = Bodega.objects.filter(descripcion=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise BodegaDuplicateError("descripcion", description=descripcion)

    @staticmethod
    def validate_unique_prefijo(prefijo: str, exclude_id: int = None) -> None:
        """Validar unicidad de prefijo."""
        if not prefijo:
            return

        queryset = Bodega.objects.filter(prefijo=prefijo)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise BodegaDuplicateError("prefijo", prefijo=prefijo)

    @staticmethod
    def create_bodega(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nueva bodega."""
        try:
            BodegaService.validate_permissions(user, "create")

            BodegaService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data

            centro_costo = data.get("centro_costo")
            if centro_costo:
                try:
                    centro_costo_int = int(centro_costo)
                    BodegaService.validate_centro_costo_exists(centro_costo_int)
                except (ValueError, TypeError):
                    raise BodegaRequiredFieldError("centro_costo")

            ciudad = data.get("ciudad")
            if ciudad:
                try:
                    ciudad_int = int(ciudad)
                    BodegaService.validate_ciudad_exists(ciudad_int)
                except (ValueError, TypeError):
                    raise BodegaRequiredFieldError("ciudad")

            truncated_descripcion = BodegaService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            truncated_prefijo = BodegaService.validate_prefijo_length(data)
            if truncated_prefijo:
                data["prefijo"] = truncated_prefijo

            truncated_direccion = BodegaService.validate_direccion_length(data)
            if truncated_direccion:
                data["direccion"] = truncated_direccion

            truncated_telefono = BodegaService.validate_telefono_length(data)
            if truncated_telefono:
                data["telefono"] = truncated_telefono

            BodegaService.validate_unique_description(data.get("descripcion"))
            BodegaService.validate_unique_prefijo(data.get("prefijo"))

            if not serializer.is_valid():
                raise BodegaValidationError(serializer.errors)

            with transaction.atomic():
                bodega = serializer.save()

                response_serializer = BodegaSerializer(bodega)
                response_data = response_serializer.data

                return {
                    "message": "Bodega creada exitosamente",
                    "data": response_data,
                }

        except (
            BodegaPermissionError,
            BodegaRequiredFieldError,
            BodegaValidationError,
            BodegaDuplicateError,
            BodegaCentroCostoNotFoundError,
            BodegaCiudadNotFoundError,
        ):
            raise
        except Exception as e:
            raise BodegaCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_bodega_exists(bodega: int) -> None:
        """Validar que la bodega existe."""
        if not Bodega.objects.filter(id=bodega).exists():
            raise BodegaNotFoundError()

    @staticmethod
    def update_bodega(
        user: "AbstractUser", bodega: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar bodega existente."""
        try:
            BodegaService.validate_permissions(user, "update")
            BodegaService.validate_bodega_exists(bodega)

            data = serializer.initial_data
            if getattr(serializer, "partial", False):
                BodegaService.validate_required_fields_update(data)
            else:
                BodegaService.validate_required_fields(data)

            centro_costo = data.get("centro_costo")
            if centro_costo:
                try:
                    centro_costo_int = int(centro_costo)
                    BodegaService.validate_centro_costo_exists(centro_costo_int)
                except (ValueError, TypeError):
                    raise BodegaRequiredFieldError("centro_costo")

            ciudad = data.get("ciudad")
            if ciudad:
                try:
                    ciudad_int = int(ciudad)
                    BodegaService.validate_ciudad_exists(ciudad_int)
                except (ValueError, TypeError):
                    raise BodegaRequiredFieldError("ciudad")

            truncated_descripcion = BodegaService.validate_descripcion_length(data)
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            truncated_prefijo = BodegaService.validate_prefijo_length(data)
            if truncated_prefijo:
                data["prefijo"] = truncated_prefijo

            truncated_direccion = BodegaService.validate_direccion_length(data)
            if truncated_direccion:
                data["direccion"] = truncated_direccion

            truncated_telefono = BodegaService.validate_telefono_length(data)
            if truncated_telefono:
                data["telefono"] = truncated_telefono

            BodegaService.validate_unique_description(
                data.get("descripcion"), exclude_id=bodega
            )
            BodegaService.validate_unique_prefijo(
                data.get("prefijo"), exclude_id=bodega
            )

            if not serializer.is_valid():
                raise BodegaValidationError(serializer.errors)

            with transaction.atomic():
                bodega = serializer.save()

                response_serializer = BodegaSerializer(bodega)
                response_data = response_serializer.data

                return {
                    "message": "Bodega modificada exitosamente",
                    "data": response_data,
                }

        except (
            BodegaPermissionError,
            BodegaNotFoundError,
            BodegaRequiredFieldError,
            BodegaValidationError,
            BodegaDuplicateError,
            BodegaCentroCostoNotFoundError,
            BodegaCiudadNotFoundError,
        ):
            raise
        except Exception as e:
            raise BodegaUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_bodega_not_in_use(bodega: int) -> None:
        """Validar que la bodega no esté siendo usada."""
        # Verificar si la bodega está asociada a items de documentos
        if DocumentoItem.objects.filter(bodega=bodega).exists():
            raise BodegaInUseError()

        # Verificar si la bodega está asociada como bodega destino en items de documentos
        if DocumentoItem.objects.filter(bodega_destino=bodega).exists():
            raise BodegaInUseError()

        # Verificar si la bodega está asociada a resoluciones
        if Resolucion.objects.filter(bodega=bodega).exists():
            raise BodegaInUseError()

        # Verificar si la bodega está asociada a consecutivos de tipo documento
        if TipoDocumentoConsecutivo.objects.filter(bodega=bodega).exists():
            raise BodegaInUseError()

        # Verificar si la bodega está asociada a saldos de productos
        if SaldoProducto.objects.filter(bodega=bodega).exists():
            raise BodegaInUseError()

    @staticmethod
    def delete_bodega(user: "AbstractUser", bodega: int) -> Dict[str, Any]:
        """Eliminar bodega."""
        try:
            BodegaService.validate_permissions(user, "delete")
            BodegaService.validate_bodega_exists(bodega)
            BodegaService.validate_bodega_not_in_use(bodega)

            bodega = Bodega.objects.get(id=bodega)

            with transaction.atomic():
                bodega.delete()

                return {
                    "message": f"Bodega {bodega.descripcion} eliminada exitosamente",
                    "data": {
                        "id": bodega.id,
                    },
                }

        except (
            BodegaPermissionError,
            BodegaNotFoundError,
            BodegaInUseError,
        ):
            raise
        except Exception as e:
            raise BodegaDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_bodega_by_id(user: "AbstractUser", bodega: int) -> Dict[str, Any]:
        """Obtener bodega por ID."""
        try:
            BodegaService.validate_permissions(user, "read")
            BodegaService.validate_bodega_exists(bodega)

            bodega = Bodega.objects.get(id=bodega)

            response_serializer = BodegaSerializer(bodega)
            response_data = response_serializer.data

            return {
                "message": "Información de bodega",
                "data": response_data,
            }

        except (
            BodegaPermissionError,
            BodegaNotFoundError,
        ):
            raise
        except Exception as e:
            raise e

    @staticmethod
    def delete_all(request):
        """Eliminar todos las bodegas usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Bodega,
                user=request.user,
                permission_name="inventory.delete_bodega",
                model_name_plural="bodegas",
                request=request,
            )

            return result

        except Exception as e:
            raise BodegaDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya bodegas en uso e intente nuevamente",
            )
