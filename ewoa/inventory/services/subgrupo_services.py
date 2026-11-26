"""
Servicios para el modelo Subgrupo
"""
from django.utils.translation import gettext as _

from typing import TYPE_CHECKING, Any, Dict

from django.contrib.auth import get_user_model

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_grupo import GrupoNotFoundError
from ewoa.inventory.errors.errores_subgrupo import (
    SubgrupoAlreadyExistsError,
    SubgrupoCreateError,
    SubgrupoDeleteError,
    SubgrupoInUseError,
    SubgrupoNotFoundError,
    SubgrupoPermissionError,
    SubgrupoRequiredFieldError,
    SubgrupoUpdateError,
    SubgrupoValidationError,
)
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.serializers.grupo import SubgrupoReadSerializer, SubgrupoSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class SubgrupoService:
    """Servicio para manejar la lógica de negocio de Subgrupo"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        permission_map = {
            "create": "inventory.add_subgrupo",
            "read": "inventory.view_subgrupo",
            "update": "inventory.change_subgrupo",
            "delete": "inventory.delete_subgrupo",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if not permission:
            raise SubgrupoValidationError(_("Acción no válida"))

        if not user.has_perm(permission):
            raise SubgrupoPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        required_fields = ["grupo", "descripcion"]

        for field in required_fields:
            if not data.get(field):
                raise SubgrupoRequiredFieldError(field)

    @staticmethod
    def validate_unique_description(
        grupo: int, descripcion: str, exclude_id: int = None
    ) -> None:
        """Validar que no exista un subgrupo con la misma descripción en el mismo grupo"""
        queryset = Subgrupo.objects.filter(grupo=grupo, descripcion=descripcion)

        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise SubgrupoAlreadyExistsError(descripcion, grupo)

    @staticmethod
    def validate_grupo_exists(grupo: int) -> None:
        """Validar que el grupo existe"""
        try:
            Grupo.objects.get(id=grupo)
        except Grupo.DoesNotExist:
            raise GrupoNotFoundError(grupo)

    @staticmethod
    def create_subgrupo(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear un nuevo subgrupo usando serializer pero manteniendo validaciones personalizadas"""
        try:
            # Validar permisos
            SubgrupoService.validate_permissions(user, "create")

            # Validaciones personalizadas primero (con datos raw)
            SubgrupoService.validate_required_fields(serializer.initial_data)

            grupo = serializer.initial_data.get("grupo")
            descripcion = serializer.initial_data.get("descripcion")

            # Validar que el grupo existe
            SubgrupoService.validate_grupo_exists(grupo)

            # Validar unicidad de descripción
            SubgrupoService.validate_unique_description(grupo, descripcion)

            # Validar con el serializer al final
            if not serializer.is_valid():
                # Convertir errores del serializer a nuestros errores personalizados
                raise SubgrupoValidationError(serializer.errors)

            # Crear el registro usando el serializer
            subgrupo = serializer.save()

            # Usar serializer para la respuesta
            response_serializer = SubgrupoSerializer(subgrupo)

            return {
                "message": "Subgrupo de producto creado exitosamente",
                "data": response_serializer.data,
            }

        except (
            SubgrupoPermissionError,
            SubgrupoRequiredFieldError,
            GrupoNotFoundError,
            SubgrupoAlreadyExistsError,
            SubgrupoValidationError,
        ):
            raise
        except Exception as e:
            raise SubgrupoCreateError(str(e))

    @staticmethod
    def update_subgrupo(
        user: "AbstractUser", subgrupo_id: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar un subgrupo existente usando serializer pero manteniendo validaciones personalizadas"""
        try:
            # Validar permisos
            SubgrupoService.validate_permissions(user, "update")

            # Verificar que el subgrupo existe
            try:
                subgrupo_instance = Subgrupo.objects.get(id=subgrupo_id)
            except Subgrupo.DoesNotExist:
                raise SubgrupoNotFoundError(subgrupo_id)

            # Validaciones personalizadas primero (con datos raw)
            SubgrupoService.validate_required_fields(serializer.initial_data)

            grupo = serializer.initial_data.get("grupo")
            descripcion = serializer.initial_data.get("descripcion")

            # Validar que el grupo existe
            SubgrupoService.validate_grupo_exists(grupo)

            # Validar unicidad de descripción
            SubgrupoService.validate_unique_description(
                grupo, descripcion, exclude_id=subgrupo_id
            )

            # Validar con el serializer al final
            if not serializer.is_valid():
                # Convertir errores del serializer a nuestros errores personalizados
                raise SubgrupoValidationError(serializer.errors)

            # Actualizar el registro usando el serializer
            subgrupo_instance = serializer.save(instance=subgrupo_instance)

            # Usar serializer para la respuesta
            response_serializer = SubgrupoSerializer(subgrupo_instance)

            return {
                "message": "Subgrupo de productos modificado exitosamente",
                "data": response_serializer.data,
            }

        except (
            SubgrupoPermissionError,
            SubgrupoRequiredFieldError,
            SubgrupoNotFoundError,
            GrupoNotFoundError,
            SubgrupoAlreadyExistsError,
            SubgrupoValidationError,
        ):
            raise
        except Exception as e:
            raise SubgrupoUpdateError(str(e))

    @staticmethod
    def delete_subgrupo(user: "AbstractUser", subgrupo: int) -> Dict[str, Any]:
        """Eliminar un subgrupo"""
        try:
            # Validar permisos
            SubgrupoService.validate_permissions(user, "delete")

            # Verificar que el subgrupo existe
            try:
                subgrupo = Subgrupo.objects.get(id=subgrupo)
            except Subgrupo.DoesNotExist:
                raise SubgrupoNotFoundError(subgrupo)

            # Verificar si está en uso (productos)
            if (
                hasattr(subgrupo, "producto_subgrupo")
                and subgrupo.producto_subgrupo.exists()
            ):
                raise SubgrupoInUseError()

            # Verificar si está en uso (pap productos)
            if (
                hasattr(subgrupo, "pap_producto_subgrupo")
                and subgrupo.pap_producto_subgrupo.exists()
            ):
                raise SubgrupoInUseError()

            # Guardar información antes de eliminar
            subgrupo_data = {
                "id": subgrupo.id,
                "descripcion": subgrupo.descripcion,
            }

            # Eliminar el subgrupo
            subgrupo.delete()

            return {
                "message": "Subgrupo de productos eliminado exitosamente",
                "data": subgrupo_data,
            }

        except (
            SubgrupoPermissionError,
            SubgrupoNotFoundError,
            SubgrupoInUseError,
        ):
            raise
        except Exception as e:
            raise SubgrupoDeleteError(str(e))

    @staticmethod
    def get_subgrupo_by_id(user: "AbstractUser", subgrupo: int) -> Dict[str, Any]:
        """Obtener un subgrupo por ID"""
        try:
            # Validar permisos
            SubgrupoService.validate_permissions(user, "read")

            # Verificar que el subgrupo existe
            try:
                subgrupo = Subgrupo.objects.get(id=subgrupo)
            except Subgrupo.DoesNotExist:
                raise SubgrupoNotFoundError(subgrupo)

            # Usar serializer para la respuesta
            serializer = SubgrupoReadSerializer(subgrupo)

            return {
                "message": "Información de subgrupo de productos",
                "data": serializer.data,
            }

        except (
            SubgrupoPermissionError,
            SubgrupoNotFoundError,
        ):
            raise
        except Exception as e:
            raise SubgrupoValidationError(str(e))

    @staticmethod
    def get_subgrupos_by_grupo(user: "AbstractUser", grupo: int) -> Dict[str, Any]:
        """Obtener subgrupos por grupo"""
        try:
            # Validar permisos
            SubgrupoService.validate_permissions(user, "read")

            # Validar que el grupo existe
            SubgrupoService.validate_grupo_exists(grupo)

            # Obtener subgrupos del grupo
            queryset = Subgrupo.objects.filter(grupo=grupo)

            # Usar serializer para la respuesta
            serializer = SubgrupoReadSerializer(queryset, many=True)

            return {
                "message": "Subgrupos por grupo obtenidos exitosamente",
                "data": serializer.data,
            }

        except (
            SubgrupoPermissionError,
            GrupoNotFoundError,
        ):
            raise
        except Exception as e:
            raise SubgrupoValidationError(str(e))

    @staticmethod
    def get_subgrupos_by_grupos(user, grupos_id_string):
        """Obtener subgrupos por lista de grupos - devuelve queryset para paginación"""
        try:
            # Validar permisos
            SubgrupoService.validate_permissions(user, "read")

            # Validar que se proporcionó el parámetro
            if not grupos_id_string:
                raise SubgrupoRequiredFieldError(campo="grupos_id")

            # Convertir string de IDs a lista
            try:
                grupos_id_list = [
                    int(id.strip()) for id in grupos_id_string.split(",") if id.strip()
                ]
            except ValueError:
                raise SubgrupoValidationError(_("Los IDs deben ser números válidos"))

            if not grupos_id_list:
                raise SubgrupoRequiredFieldError(campo="grupos_id")

            # Validar que todos los grupos existen
            for grupo in grupos_id_list:
                SubgrupoService.validate_grupo_exists(grupo)

            # Obtener queryset de subgrupos de los grupos especificados
            queryset = Subgrupo.objects.filter(grupo__in=grupos_id_list).order_by(
                "grupo", "descripcion"
            )

            # Devolver el queryset para que la vista maneje la paginación
            return queryset

        except (
            SubgrupoPermissionError,
            SubgrupoRequiredFieldError,
            SubgrupoValidationError,
            GrupoNotFoundError,
        ):
            raise
        except Exception as e:
            raise SubgrupoValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """Eliminar todos los subgrupos usando el servicio genérico"""
        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Subgrupo,
                user=request.user,
                permission_name="inventory.delete_subgrupo",
                model_name_plural="subgrupos",
                request=request,
            )

            return result
        except Exception as e:
            raise SubgrupoValidationError(str(e))
