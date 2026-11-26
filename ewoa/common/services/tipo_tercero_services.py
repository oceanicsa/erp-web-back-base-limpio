from django.contrib.auth import get_user_model

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.errors.errores_tipo_tercero import (
    TipoTerceroAlreadyExistsError,
    TipoTerceroCreateError,
    TipoTerceroDeleteError,
    TipoTerceroInUseError,
    TipoTerceroNotFoundError,
    TipoTerceroPermissionError,
    TipoTerceroRequiredFieldError,
    TipoTerceroUpdateError,
)
from ewoa.common.models.tercero import TipoTercero
from ewoa.common.serializers.tercero import TipoTerceroSerializer
from ewoa.common.services.delete_all_service import DeleteAllService

User = get_user_model()


class TipoTerceroService:
    """Servicio para manejar la lógica de negocio de TipoTercero"""

    @staticmethod
    def validate_permissions(user, action):
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise TipoTerceroPermissionError()

        permission_map = {
            "create": "common.add_tipotercero",
            "read": "common.view_tipotercero",
            "update": "common.change_tipotercero",
            "delete": "common.delete_tipotercero",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TipoTerceroPermissionError()

    @staticmethod
    def validate_required_fields(data):
        """Validar campos requeridos"""
        if not data.get("descripcion"):
            raise TipoTerceroRequiredFieldError(campo="descripcion")

    @staticmethod
    def validate_unique_description(descripcion, exclude_id=None):
        """Validar que la descripción sea única"""
        queryset = TipoTercero.objects.filter(descripcion__iexact=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise TipoTerceroAlreadyExistsError(descripcion=descripcion)

    @staticmethod
    def create_tipo_tercero(user, data):
        """Crear nuevo tipo de tercero"""
        try:
            TipoTerceroService.validate_permissions(user, "create")

            TipoTerceroService.validate_required_fields(data)

            TipoTerceroService.validate_unique_description(data["descripcion"])

            serializer = TipoTerceroSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            tipo_tercero = serializer.save()

            serializer = TipoTerceroSerializer(tipo_tercero)
            response_data = serializer.data

            return {
                "message": "Tipo de tercero creado exitosamente",
                "data": response_data,
            }

        except (
            TipoTerceroPermissionError,
            TipoTerceroRequiredFieldError,
            TipoTerceroAlreadyExistsError,
            TipoTerceroCreateError,
        ):
            raise
        except Exception as e:
            raise TipoTerceroCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def update_tipo_tercero(user, tipo_tercero, data):
        """Actualizar tipo de tercero existente"""
        try:
            TipoTerceroService.validate_permissions(user, "update")

            TipoTerceroService.validate_required_fields(data)

            try:
                tipo_tercero = TipoTercero.objects.get(id=tipo_tercero)
            except TipoTercero.DoesNotExist:
                raise TipoTerceroNotFoundError()

            TipoTerceroService.validate_unique_description(
                data["descripcion"], exclude_id=tipo_tercero.id
            )

            serializer = TipoTerceroSerializer(tipo_tercero, data=data)
            serializer.is_valid(raise_exception=True)
            tipo_tercero = serializer.save()

            serializer = TipoTerceroSerializer(tipo_tercero)
            response_data = serializer.data

            return {
                "message": "Tipo de tercero modificado exitosamente",
                "data": response_data,
            }

        except (
            TipoTerceroPermissionError,
            TipoTerceroRequiredFieldError,
            TipoTerceroAlreadyExistsError,
            TipoTerceroUpdateError,
            TipoTerceroNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoTerceroUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def delete_tipo_tercero(user, tipo_tercero):
        """Eliminar tipo de tercero"""
        try:
            TipoTerceroService.validate_permissions(user, "delete")

            try:
                tipo_tercero = TipoTercero.objects.get(id=tipo_tercero)
            except TipoTercero.DoesNotExist:
                raise TipoTerceroNotFoundError()

            if (
                hasattr(tipo_tercero, "tercero_set")
                and tipo_tercero.tercero_set.exists()
            ):
                raise TipoTerceroInUseError()

            tipo_tercero_data = {
                "id": tipo_tercero.id,
                "descripcion": tipo_tercero.descripcion,
            }

            tipo_tercero.delete()

            return {
                "message": "Tipo de tercero eliminado exitosamente",
                "data": tipo_tercero_data,
            }

        except (
            TipoTerceroPermissionError,
            TipoTerceroNotFoundError,
            TipoTerceroInUseError,
        ):
            raise
        except Exception as e:
            raise TipoTerceroDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_tipo_tercero_by_id(user, tipo_tercero):
        """Obtener tipo de tercero por ID con validación de permisos"""
        try:
            TipoTerceroService.validate_permissions(user, "read")

            try:
                tipo_tercero = TipoTercero.objects.get(id=tipo_tercero)
            except TipoTercero.DoesNotExist:
                raise TipoTerceroNotFoundError()

            serializer = TipoTerceroSerializer(tipo_tercero)
            response_data = serializer.data

            return {"message": "Información de Tipo de Tercero", "data": response_data}

        except (TipoTerceroPermissionError, TipoTerceroNotFoundError):
            raise
        except Exception as e:
            raise TipoTerceroNotFoundError()

    @staticmethod
    def delete_all(request):
        """Eliminar todos los tipos de tercero usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=TipoTercero,
                user=request.user,
                permission_name="common.delete_tipotercero",
                model_name_plural="tipos de tercero",
                request=request,
            )

            return result

        except Exception as e:
            raise TipoTerceroDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tipos de tercero en uso e intente nuevamente",
            )
