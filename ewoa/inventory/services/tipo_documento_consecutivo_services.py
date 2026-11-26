from itertools import product
from typing import TYPE_CHECKING, Any, Dict, List

from django.contrib.auth import get_user_model
from django.db import transaction

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_tipo_documento_consecutivo import (
    TipoDocumentoConsecutivoAlreadyExistsError,
    TipoDocumentoConsecutivoCreateError,
    TipoDocumentoConsecutivoDeleteError,
    TipoDocumentoConsecutivoInUseError,
    TipoDocumentoConsecutivoNotFoundError,
    TipoDocumentoConsecutivoPermissionError,
    TipoDocumentoConsecutivoRequiredFieldError,
    TipoDocumentoConsecutivoUpdateError,
    TipoDocumentoConsecutivoValidationError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.tipo_documento import TipoDocumento, TipoDocumentoConsecutivo
from ewoa.inventory.serializers.tipo_documento import (
    TipoDocumentoConsecutivoReadSerializer,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class TipoDocumentoConsecutivoService:
    """
    Servicio para manejar la lógica de negocio de TipoDocumentoConsecutivo.
    """

    @staticmethod
    @transaction.atomic
    def asegurar_matriz_consecutivos_faltantes() -> int:
        """Crea filas con consecutivo 0 para cada tipo activo × bodega activa.

        La tabla de consecutivos solo mostraba registros ya creados (p. ej. al usar un
        tipo). Devuelve cuántas filas nuevas se insertaron.
        """
        tipo_ids = list(
            TipoDocumento.objects.filter(activo=True).values_list("id", flat=True)
        )
        bodega_ids = list(
            Bodega.objects.filter(activo=True).values_list("id", flat=True)
        )
        if not tipo_ids or not bodega_ids:
            return 0

        existentes = set(
            TipoDocumentoConsecutivo.objects.values_list(
                "tipo_documento_id", "bodega_id"
            )
        )
        nuevos = [
            TipoDocumentoConsecutivo(
                tipo_documento_id=tipo_id,
                bodega_id=bodega_id,
                consecutivo=0,
            )
            for tipo_id, bodega_id in product(tipo_ids, bodega_ids)
            if (tipo_id, bodega_id) not in existentes
        ]
        if not nuevos:
            return 0
        TipoDocumentoConsecutivo.objects.bulk_create(nuevos, ignore_conflicts=True)
        return len(nuevos)

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        if not user.is_authenticated:
            raise TipoDocumentoConsecutivoPermissionError()

        permission_map = {
            "create": "inventory.add_tipodocumentoconsecutivo",
            "read": "inventory.view_tipodocumentoconsecutivo",
            "update": "inventory.change_tipodocumentoconsecutivo",
            "delete": "inventory.delete_tipodocumentoconsecutivo",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TipoDocumentoConsecutivoPermissionError()

    @staticmethod
    def get_required_fields_for_create() -> List[str]:
        """
        Obtener campos requeridos para CREATE.
        """
        return [
            "tipo_documento",
            "bodega",
            "consecutivo",
        ]

    @staticmethod
    def get_required_fields_for_update() -> List[str]:
        """
        Obtener campos requeridos para UPDATE.
        """
        return [
            "tipo_documento",
            "bodega",
            "consecutivo",
        ]

    @staticmethod
    def validate_required_fields(
        data: Dict[str, Any], operation: str = "create"
    ) -> None:
        """
        Validar campos requeridos según la operación.
        """
        if operation == "update":
            required_fields = (
                TipoDocumentoConsecutivoService.get_required_fields_for_update()
            )
        else:
            required_fields = (
                TipoDocumentoConsecutivoService.get_required_fields_for_create()
            )

        for field in required_fields:
            if not data.get(field) and data.get(field) != 0:
                raise TipoDocumentoConsecutivoRequiredFieldError(campo=field)

    @staticmethod
    def validate_unique_fields(data: Dict[str, Any], exclude: int = None) -> None:
        """
        Validar campos únicos (combinación tipo_documento + bodega)
        """
        tipo_documento = data.get("tipo_documento")
        bodega = data.get("bodega")

        if tipo_documento and bodega:
            queryset = TipoDocumentoConsecutivo.objects.filter(
                tipo_documento=tipo_documento, bodega=bodega
            )
            if exclude:
                queryset = queryset.exclude(id=exclude)

            if queryset.exists():
                raise TipoDocumentoConsecutivoAlreadyExistsError()

    @staticmethod
    def validate_foreign_keys(data: Dict[str, Any]) -> None:
        """
        Validar existencia de claves foráneas.
        """
        tipo_documento = data.get("tipo_documento")
        bodega = data.get("bodega")

        if tipo_documento:
            if not TipoDocumento.objects.filter(id=tipo_documento).exists():
                raise TipoDocumentoConsecutivoValidationError(
                    mensaje="Tipo de documento no existe",
                    solucion="Seleccione un tipo de documento válido",
                    campo="tipo_documento",
                )

        if bodega:
            if not Bodega.objects.filter(id=bodega).exists():
                raise TipoDocumentoConsecutivoValidationError(
                    mensaje="Bodega no existe",
                    solucion="Seleccione una bodega válida",
                    campo="bodega",
                )

    @staticmethod
    def validate_business_rules(data: Dict[str, Any]) -> None:
        """
        Validar reglas de negocio específicas.
        """
        consecutivo = data.get("consecutivo")

        if consecutivo is not None:
            try:
                consecutivo_int = int(consecutivo)
                if consecutivo_int < 0:
                    raise TipoDocumentoConsecutivoValidationError(
                        mensaje="El consecutivo debe ser un número entero positivo o cero",
                        solucion="Proporcione un valor numérico válido mayor o igual a cero",
                        campo="consecutivo",
                    )
            except (ValueError, TypeError):
                raise TipoDocumentoConsecutivoValidationError(
                    mensaje="El consecutivo debe ser un número entero válido",
                    solucion="Proporcione un valor numérico válido",
                    campo="consecutivo",
                )

    @staticmethod
    @transaction.atomic
    def create_tipo_documento_consecutivo(
        user: "AbstractUser", serializer
    ) -> Dict[str, Any]:
        """
        Crear nuevo tipo documento consecutivo.
        """
        try:
            TipoDocumentoConsecutivoService.validate_permissions(user, "create")

            data = serializer.initial_data

            TipoDocumentoConsecutivoService.validate_required_fields(data, "create")

            TipoDocumentoConsecutivoService.validate_foreign_keys(data)

            TipoDocumentoConsecutivoService.validate_business_rules(data)

            TipoDocumentoConsecutivoService.validate_unique_fields(data)

            serializer.is_valid(raise_exception=True)
            tipo_documento_consecutivo = serializer.save()

            response_serializer = TipoDocumentoConsecutivoReadSerializer(
                tipo_documento_consecutivo
            )
            response_data = response_serializer.data

            return {
                "message": "Tipo documento consecutivo creado exitosamente",
                "data": response_data,
            }

        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoRequiredFieldError,
            TipoDocumentoConsecutivoAlreadyExistsError,
            TipoDocumentoConsecutivoValidationError,
            TipoDocumentoConsecutivoCreateError,
        ):
            raise
        except Exception as e:
            raise TipoDocumentoConsecutivoCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    @transaction.atomic
    def update_tipo_documento_consecutivo(
        user: "AbstractUser", tipo_documento_consecutivo_id: int, serializer: Any
    ) -> Dict[str, Any]:
        """
        Actualizar tipo documento consecutivo existente.
        """
        try:
            TipoDocumentoConsecutivoService.validate_permissions(user, "update")

            data = serializer.initial_data

            try:
                tipo_documento_consecutivo = TipoDocumentoConsecutivo.objects.get(
                    id=tipo_documento_consecutivo_id
                )
            except TipoDocumentoConsecutivo.DoesNotExist:
                raise TipoDocumentoConsecutivoNotFoundError()

            TipoDocumentoConsecutivoService.validate_required_fields(data, "update")

            TipoDocumentoConsecutivoService.validate_foreign_keys(data)

            TipoDocumentoConsecutivoService.validate_business_rules(data)

            TipoDocumentoConsecutivoService.validate_unique_fields(
                data, exclude=tipo_documento_consecutivo_id
            )

            serializer.is_valid(raise_exception=True)
            tipo_documento_consecutivo = serializer.save()

            response_serializer = TipoDocumentoConsecutivoReadSerializer(
                tipo_documento_consecutivo
            )
            response_data = response_serializer.data

            return {
                "message": "Tipo documento consecutivo modificado exitosamente",
                "data": response_data,
            }

        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoRequiredFieldError,
            TipoDocumentoConsecutivoAlreadyExistsError,
            TipoDocumentoConsecutivoValidationError,
            TipoDocumentoConsecutivoUpdateError,
            TipoDocumentoConsecutivoNotFoundError,
        ):
            raise
        except Exception as e:
            raise TipoDocumentoConsecutivoUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    @transaction.atomic
    def delete_tipo_documento_consecutivo(
        user: "AbstractUser", tipo_documento_consecutivo: int
    ) -> Dict[str, Any]:
        """
        Eliminar tipo documento consecutivo.
        """
        try:
            TipoDocumentoConsecutivoService.validate_permissions(user, "delete")

            try:
                tipo_documento_consecutivo = TipoDocumentoConsecutivo.objects.get(
                    id=tipo_documento_consecutivo
                )
            except TipoDocumentoConsecutivo.DoesNotExist:
                raise TipoDocumentoConsecutivoNotFoundError()

            tipo_documento_consecutivo_data = {
                "id": tipo_documento_consecutivo.id,
                "tipo_documento": tipo_documento_consecutivo.tipo_documento.id,
                "bodega": tipo_documento_consecutivo.bodega.id,
                "consecutivo": tipo_documento_consecutivo.consecutivo,
            }

            if TipoDocumentoConsecutivo.objects.filter(
                tipo_documento=tipo_documento_consecutivo.tipo_documento,
                bodega=tipo_documento_consecutivo.bodega,
            ).exists():
                raise TipoDocumentoConsecutivoInUseError()

            tipo_documento_consecutivo.delete()

            return {
                "message": "Tipo documento consecutivo eliminado exitosamente",
                "data": tipo_documento_consecutivo_data,
            }

        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoNotFoundError,
            TipoDocumentoConsecutivoInUseError,
        ):
            raise
        except Exception as e:
            raise TipoDocumentoConsecutivoDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_tipo_documento_consecutivo_by(
        user: "AbstractUser", tipo_documento_consecutivo: int
    ) -> Dict[str, Any]:
        """
        Obtener tipo documento consecutivo por ID con validación de permisos.
        """
        try:
            TipoDocumentoConsecutivoService.validate_permissions(user, "read")

            try:
                tipo_documento_consecutivo = (
                    TipoDocumentoConsecutivo.objects.select_related(
                        "tipo_documento", "bodega"
                    ).get(id=tipo_documento_consecutivo)
                )
            except TipoDocumentoConsecutivo.DoesNotExist:
                raise TipoDocumentoConsecutivoNotFoundError()

            serializer = TipoDocumentoConsecutivoReadSerializer(
                tipo_documento_consecutivo
            )
            response_data = serializer.data

            return {
                "message": "Información de tipo documento consecutivo",
                "data": response_data,
            }

        except (
            TipoDocumentoConsecutivoPermissionError,
            TipoDocumentoConsecutivoNotFoundError,
        ):
            raise
        except Exception:
            raise TipoDocumentoConsecutivoNotFoundError()

    @staticmethod
    def delete_all(request):
        """
        Eliminar todos los tipos de documentos consecutivos usando el servicio genérico.
        """
        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=TipoDocumentoConsecutivo,
                user=request.user,
                permission_name="inventory.delete_tipodocumentoconsecutivo",
                model_name_plural="tipos de documentos consecutivos",
                request=request,
            )

            return result

        except Exception as e:
            raise TipoDocumentoConsecutivoDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya tipos de documentos consecutivos en uso e intente nuevamente",
            )
