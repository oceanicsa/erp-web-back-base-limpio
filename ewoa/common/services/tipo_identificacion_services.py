"""Servicios para Tipo de Identificación."""

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Case, IntegerField, When

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_tipo_identificacion import (
    TipoIdentificacionCreateError,
    TipoIdentificacionDeleteError,
    TipoIdentificacionDuplicateError,
    TipoIdentificacionInUseError,
    TipoIdentificacionNotFoundError,
    TipoIdentificacionPermissionError,
    TipoIdentificacionRequiredFieldError,
    TipoIdentificacionUpdateError,
    TipoIdentificacionValidationError,
)
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.serializers.tercero import TipoDeIdentificacionSerializer
from ewoa.common.services.delete_all_service import DeleteAllService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()

# Orden DIAN para selects de formulario (listar_display_name): NIT, CC, TI, Pasaporte.
CODIGO_DIAN_ORDEN_LISTAR_FORMULARIO = ("31", "13", "12", "41")


class TipoIdentificacionService:
    """Servicio para manejar la lógica de negocio de Tipo de Identificación."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise TipoIdentificacionPermissionError()

        permission_map = {
            "create": "common.add_tipodeidentificacion",
            "read": "common.view_tipodeidentificacion",
            "update": "common.change_tipodeidentificacion",
            "delete": "common.delete_tipodeidentificacion",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TipoIdentificacionPermissionError()

    @staticmethod
    def queryset_para_listar_formulario():
        """
        Tipos de identificación para formularios, priorizando códigos DIAN
        31 → 13 → 12 → 41; el resto después (por descripción).
        """
        prioridad = CODIGO_DIAN_ORDEN_LISTAR_FORMULARIO
        whens = [
            When(codigo_dian=codigo, then=pos) for pos, codigo in enumerate(prioridad)
        ]
        return (
            TipoDeIdentificacion.objects.all()
            .annotate(
                _orden_formulario=Case(
                    *whens,
                    default=len(prioridad),
                    output_field=IntegerField(),
                )
            )
            .order_by("_orden_formulario", "descripcion")
        )

    @staticmethod
    def normalize_payload(data: Dict[str, Any]) -> None:
        """Normaliza opcionales y booleanos enviados vacíos desde el front."""
        if data.get("faclatam_id") in (0, "0"):
            data["faclatam_id"] = None
        for campo_bool in ("requiere_nombre_completo", "reportar_direccion"):
            if campo_bool in data and data[campo_bool] in ("", None):
                data[campo_bool] = False

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos."""
        required_fields = [
            "descripcion",
            "codigo_dian",
            "requiere_nombre_completo",
            "reportar_direccion",
        ]

        for field in required_fields:
            if field in ["requiere_nombre_completo", "reportar_direccion"]:
                if field not in data:
                    data[field] = False
            else:
                if field not in data or data[field] is None or data[field] == "":
                    raise TipoIdentificacionRequiredFieldError(field)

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
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar unicidad de descripción."""
        if not descripcion:
            return

        queryset = TipoDeIdentificacion.objects.filter(descripcion=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise TipoIdentificacionDuplicateError("descripcion")

    @staticmethod
    def create_tipo_identificacion(
        user: "AbstractUser", serializer: Any
    ) -> Dict[str, Any]:
        """Crear nuevo tipo de identificación."""
        try:
            TipoIdentificacionService.validate_permissions(user, "create")

            TipoIdentificacionService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            TipoIdentificacionService.normalize_payload(data)

            truncated_descripcion = (
                TipoIdentificacionService.validate_descripcion_length(data)
            )
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            TipoIdentificacionService.validate_unique_description(
                data.get("descripcion")
            )

            if not serializer.is_valid():
                raise TipoIdentificacionValidationError(serializer.errors)

            with transaction.atomic():
                tipo_identificacion = serializer.save()

                response_serializer = TipoDeIdentificacionSerializer(
                    tipo_identificacion
                )
                response_data = response_serializer.data

                return {
                    "message": "Tipo de identificación creado exitosamente",
                    "data": response_data,
                }

        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionRequiredFieldError,
            TipoIdentificacionValidationError,
            TipoIdentificacionDuplicateError,
        ):
            raise
        except Exception as e:
            raise TipoIdentificacionCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_tipo_identificacion_exists(tipo_id: int) -> None:
        """Validar que el tipo de identificación existe."""
        if not TipoDeIdentificacion.objects.filter(id=tipo_id).exists():
            raise TipoIdentificacionNotFoundError()

    @staticmethod
    def update_tipo_identificacion(
        user: "AbstractUser", tipo_id: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar tipo de identificación existente."""
        try:
            TipoIdentificacionService.validate_permissions(user, "update")
            TipoIdentificacionService.validate_tipo_identificacion_exists(tipo_id)

            TipoIdentificacionService.validate_required_fields(serializer.initial_data)

            data = serializer.initial_data
            TipoIdentificacionService.normalize_payload(data)

            truncated_descripcion = (
                TipoIdentificacionService.validate_descripcion_length(data)
            )
            if truncated_descripcion:
                data["descripcion"] = truncated_descripcion

            TipoIdentificacionService.validate_unique_description(
                data.get("descripcion"), exclude_id=tipo_id
            )

            if not serializer.is_valid():
                raise TipoIdentificacionValidationError(serializer.errors)

            with transaction.atomic():
                tipo_identificacion = serializer.save()

                response_serializer = TipoDeIdentificacionSerializer(
                    tipo_identificacion
                )
                response_data = response_serializer.data

                return {
                    "message": "Tipo de identificación modificado exitosamente",
                    "data": response_data,
                }

        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionNotFoundError,
            TipoIdentificacionRequiredFieldError,
            TipoIdentificacionValidationError,
            TipoIdentificacionDuplicateError,
        ):
            raise
        except Exception as e:
            raise TipoIdentificacionUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def validate_tipo_identificacion_not_in_use(tipo_id: int) -> None:
        """Validar que el tipo de identificación no esté siendo usado."""

        if Tercero.objects.filter(tipo_identificacion_id=tipo_id).exists():
            raise TipoIdentificacionInUseError()

    @staticmethod
    def delete_tipo_identificacion(
        user: "AbstractUser", tipo_id: int
    ) -> Dict[str, Any]:
        """Eliminar tipo de identificación."""
        try:
            TipoIdentificacionService.validate_permissions(user, "delete")
            TipoIdentificacionService.validate_tipo_identificacion_exists(tipo_id)
            TipoIdentificacionService.validate_tipo_identificacion_not_in_use(tipo_id)

            tipo_identificacion = TipoDeIdentificacion.objects.get(id=tipo_id)

            with transaction.atomic():
                tipo_identificacion.delete()

                return {
                    "message": "Tipo de identificación eliminado exitosamente",
                    "data": {
                        "id": tipo_id,
                    },
                }

        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionNotFoundError,
            TipoIdentificacionInUseError,
        ):
            raise
        except Exception as e:
            raise TipoIdentificacionDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_tipo_identificacion_by_id(
        user: "AbstractUser", tipo_id: int
    ) -> Dict[str, Any]:
        """Obtener tipo de identificación por ID."""
        try:
            TipoIdentificacionService.validate_permissions(user, "read")
            TipoIdentificacionService.validate_tipo_identificacion_exists(tipo_id)

            tipo_identificacion = TipoDeIdentificacion.objects.get(id=tipo_id)

            response_serializer = TipoDeIdentificacionSerializer(tipo_identificacion)
            response_data = response_serializer.data

            return {
                "message": "Información de tipo de identificación",
                "data": response_data,
            }

        except (
            TipoIdentificacionPermissionError,
            TipoIdentificacionNotFoundError,
        ):
            raise
        except Exception as e:
            raise e

    @staticmethod
    def delete_all(request):
        """Eliminar todos las tipos de identificación usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=TipoDeIdentificacion,
                user=request.user,
                permission_name="common.delete_tipodeidentificacion",
                model_name_plural="tipos de identificación",
                request=request,
            )

            return result

        except Exception as e:
            raise TipoIdentificacionDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tipos de identificación en uso e intente nuevamente",
            )
