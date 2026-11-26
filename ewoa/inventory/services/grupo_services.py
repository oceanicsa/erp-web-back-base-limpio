from django.contrib.auth import get_user_model

from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_grupo import (
    GrupoAlreadyExistsError,
    GrupoCreateError,
    GrupoDeleteError,
    GrupoInUseError,
    GrupoNotFoundError,
    GrupoPermissionError,
    GrupoRequiredFieldError,
    GrupoUpdateError,
)
from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.serializers.grupo import GrupoSerializer

User = get_user_model()


class GrupoService:
    """Servicio para manejar la lógica de negocio de Grupo"""

    @staticmethod
    def validate_permissions(user, action):
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise GrupoPermissionError()

        permission_map = {
            "create": "core.add_grupo",
            "read": "core.view_grupo",
            "update": "core.change_grupo",
            "delete": "core.delete_grupo",
        }

        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise GrupoPermissionError()

    @staticmethod
    def validate_required_fields(data):
        """Validar campos requeridos"""
        if not data.get("descripcion"):
            raise GrupoRequiredFieldError(campo="descripcion")

    @staticmethod
    def validate_unique_description(descripcion, exclude_id=None):
        """Validar que la descripción sea única"""
        queryset = Grupo.objects.filter(descripcion__iexact=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise GrupoAlreadyExistsError(descripcion=descripcion)

    @staticmethod
    def _asociar_grupo_a_unica_seccion_kds(grupo: Grupo, user) -> None:
        """
        Si la bodega del usuario tiene exactamente una sección KDS, asocia el
        grupo nuevo a ella.

        No hace nada si el usuario no tiene bodega, o si esa bodega tiene 0 o
        más de 1 sección KDS.
        """
        from ewoa.pos.models.kds import PosKdsGrupoSeccion, PosKdsSeccion

        bodega_id = getattr(user, "bodega_id", None)
        if not bodega_id:
            return

        secciones_qs = PosKdsSeccion.objects.filter(bodega_id=bodega_id).only(
            "id", "bodega_id"
        )
        if secciones_qs.count() != 1:
            return

        seccion = secciones_qs.first()
        if seccion is None or seccion.bodega_id is None:
            return

        PosKdsGrupoSeccion.objects.get_or_create(
            grupo_id=grupo.id,
            bodega_id=seccion.bodega_id,
            defaults={"seccion_id": seccion.id},
        )

    @staticmethod
    def create_grupo(user, data):
        """Crear nuevo grupo"""
        try:
            # Validar permisos
            GrupoService.validate_permissions(user, "create")

            # Validar campos requeridos
            GrupoService.validate_required_fields(data)

            # Validar unicidad
            GrupoService.validate_unique_description(data["descripcion"])

            # Crear el registro usando el serializer
            serializer = GrupoSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            grupo = serializer.save()

            GrupoService._asociar_grupo_a_unica_seccion_kds(grupo, user)

            # Usar serializer para la respuesta
            serializer = GrupoSerializer(grupo)
            response_data = serializer.data

            return {"message": "Grupo creado exitosamente", "data": response_data}

        except (
            GrupoPermissionError,
            GrupoRequiredFieldError,
            GrupoAlreadyExistsError,
            GrupoCreateError,
        ):
            raise
        except Exception as e:
            raise GrupoCreateError(
                mensaje=str(e),
                solucion="Verificar Grupo no se haya eliminado. Recargar datos.",
            )

    @staticmethod
    def update_grupo(user, grupo_id, data):
        """Actualizar grupo existente"""
        try:
            # Validar permisos
            GrupoService.validate_permissions(user, "update")

            # Validar campos requeridos
            GrupoService.validate_required_fields(data)

            # Obtener el registro
            try:
                grupo = Grupo.objects.get(id=grupo_id)
            except Grupo.DoesNotExist:
                raise GrupoNotFoundError()

            # Validar unicidad (excluyendo el registro actual)
            GrupoService.validate_unique_description(
                data["descripcion"], exclude_id=grupo_id
            )

            # Actualizar el registro usando el serializer
            serializer = GrupoSerializer(grupo, data=data)
            serializer.is_valid(raise_exception=True)
            grupo = serializer.save()

            # Usar serializer para la respuesta
            serializer = GrupoSerializer(grupo)
            response_data = serializer.data

            return {
                "message": "Grupo modificado exitosamente",
                "data": response_data,
            }

        except (
            GrupoPermissionError,
            GrupoRequiredFieldError,
            GrupoAlreadyExistsError,
            GrupoUpdateError,
            GrupoNotFoundError,
        ):
            raise
        except Exception as e:
            raise GrupoUpdateError(
                mensaje=str(e),
                solucion="Verificar Grupo no se haya eliminado. Recargar datos.",
            )

    @staticmethod
    def delete_grupo(user, grupo_id):
        """Eliminar grupo"""
        try:
            # Validar permisos
            GrupoService.validate_permissions(user, "delete")

            # Obtener el registro
            try:
                grupo = Grupo.objects.get(id=grupo_id)
            except Grupo.DoesNotExist:
                raise GrupoNotFoundError()

            tiene_subgrupos = grupo.subgrupos.exists()
            tiene_productos = grupo.producto_grupo.exists()
            if tiene_subgrupos and tiene_productos:
                raise GrupoInUseError(motivo="subgrupos_y_productos")
            if tiene_subgrupos:
                raise GrupoInUseError(motivo="subgrupos")
            if tiene_productos:
                raise GrupoInUseError(motivo="productos")

            from ewoa.pos.models.kds import PosKdsGrupoSeccion

            PosKdsGrupoSeccion.objects.filter(grupo=grupo).delete()

            # Guardar datos antes de eliminar
            grupo_data = {
                "id": grupo.id,
                "descripcion": grupo.descripcion,
            }

            # Eliminar el registro
            grupo.delete()

            return {
                "message": "Grupo eliminado exitosamente",
                "data": grupo_data,
            }

        except (
            GrupoPermissionError,
            GrupoNotFoundError,
            GrupoInUseError,
        ):
            raise
        except Exception as e:
            raise GrupoDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_grupo_by_id(user, grupo_id):
        """Obtener grupo por ID con validación de permisos"""
        try:
            # Validar permisos
            GrupoService.validate_permissions(user, "read")

            # Obtener el registro
            try:
                grupo = Grupo.objects.get(id=grupo_id)
            except Grupo.DoesNotExist:
                raise GrupoNotFoundError()

            # Usar serializer para la respuesta
            serializer = GrupoSerializer(grupo)
            response_data = serializer.data

            return {"message": "Información de Grupo", "data": response_data}

        except (GrupoPermissionError, GrupoNotFoundError):
            raise
        except Exception:
            raise GrupoNotFoundError()

    @staticmethod
    def delete_all(request):
        """Eliminar todos los grupos usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=Grupo,
                user=request.user,
                permission_name="core.delete_grupo",
                model_name_plural="grupos",
                request=request,
            )

            return result
        except Exception as e:
            raise GrupoDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya grupos en uso e intente nuevamente",
            )
