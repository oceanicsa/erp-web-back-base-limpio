from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, List

from django.contrib.auth import get_user_model

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoAlreadyExistsError,
    FormaPagoCreateError,
    FormaPagoDeleteError,
    FormaPagoInUseError,
    FormaPagoNotFoundError,
    FormaPagoPermissionError,
    FormaPagoPlazosError,
    FormaPagoRequiredFieldError,
    FormaPagoUpdateError,
    FormaPagoValidationError,
)
from ewoa.inventory.models.forma_pago import (
    FormaDePago,
    FormaDePagoPlazo,
    ValoresMetodoDePagoDian,
)
from ewoa.inventory.serializers.forma_pago import FormaDePagoSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class FormaPagoService:
    """Servicio para manejar la lógica de negocio de FormaDePago"""

    @staticmethod
    def plazo_credito_parametrizacion() -> Dict[str, int]:
        """Plazo único de crédito en la parametrización inicial."""
        return {"dias": 30, "porc_valor": 100, "porc_iva": 100}

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise FormaPagoPermissionError()

        permission_map = {
            "create": "inventory.add_formadepago",
            "read": "inventory.view_formadepago",
            "update": "inventory.change_formadepago",
            "delete": "inventory.delete_formadepago",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise FormaPagoPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        if not data.get("descripcion"):
            raise FormaPagoRequiredFieldError(campo="descripcion")

    @staticmethod
    def validate_unique_description(descripcion: str, exclude_id: int = None) -> None:
        """Validar que la descripción sea única"""
        queryset = FormaDePago.objects.filter(descripcion__iexact=descripcion)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise FormaPagoAlreadyExistsError(descripcion=descripcion)

    @staticmethod
    def metodo_pago_dian_es_credito(serializer: Any) -> bool:
        """
        Indica si el método DIAN efectivo es Crédito.

        Usa `metodo_pago_dian` del payload si viene; si no y hay instancia,
        conserva el valor guardado (útil en PATCH sin tocar método).
        """
        initial = getattr(serializer, "initial_data", None) or {}
        instance = getattr(serializer, "instance", None)

        if "metodo_pago_dian" in initial:
            raw = initial.get("metodo_pago_dian")
        elif instance is not None:
            raw = getattr(instance, "metodo_pago_dian", None)
        else:
            raw = None

        try:
            return int(raw) == int(ValoresMetodoDePagoDian.CREDITO)
        except (TypeError, ValueError):
            return False

    @staticmethod
    def obtener_plazos_para_guardado(serializer: Any) -> List[Dict[str, Any]]:
        """
        Lista de plazos a persistir cuando aplica método Crédito.

        Si en actualización parcial no se envían plazos, se mantienen los de BD.
        """
        initial = getattr(serializer, "initial_data", None) or {}
        instance = getattr(serializer, "instance", None)

        if initial is not None and "plazos" in initial:
            return list(initial.get("plazos") or [])
        if instance is not None:
            return [
                {
                    "dias": plazo.plazo,
                    "porc_valor": plazo.porcentaje_valor,
                    "porc_iva": plazo.porcentaje_iva,
                }
                for plazo in instance.plazos.all().order_by("id")
            ]
        return []

    @staticmethod
    def validate_plazos(plazos_data: List[Dict[str, Any]]) -> None:
        """Validar estructura y reglas de plazos"""

        if not plazos_data:
            raise FormaPagoPlazosError(info="Se requiere al menos un plazo")

        total_porc_valor = Decimal("0")
        total_porc_iva = Decimal("0")

        for plazo in plazos_data:
            if not all(key in plazo for key in ["dias", "porc_valor", "porc_iva"]):
                raise FormaPagoPlazosError(info="Faltan campos requeridos en plazo")

            if plazo["dias"] < 0:
                raise FormaPagoPlazosError(
                    info=f"Los días deben ser mayor o igual a 0, valor recibido: {plazo['dias']}"
                )

            porc_valor = Decimal(str(plazo["porc_valor"]))
            porc_iva = Decimal(str(plazo["porc_iva"]))

            if porc_valor <= 0 or porc_valor > 100:
                raise FormaPagoPlazosError(
                    info=f"Porcentaje de valor debe ser mayor a 0 y menor o igual a 100, valor recibido: {porc_valor}"
                )

            if porc_iva <= 0 or porc_iva > 100:
                raise FormaPagoPlazosError(
                    info=f"Porcentaje de IVA debe ser mayor a 0 y menor o igual a 100, valor recibido: {porc_iva}"
                )

            total_porc_valor += porc_valor
            total_porc_iva += porc_iva

        if total_porc_valor != Decimal("100"):
            raise FormaPagoPlazosError(
                info=f"La sumatoria de porcentaje de valor debe ser 100%, total actual: {total_porc_valor}%"
            )

        if total_porc_iva != Decimal("100"):
            raise FormaPagoPlazosError(
                info=f"La sumatoria de porcentaje de IVA debe ser 100%, total actual: {total_porc_iva}%"
            )

    @staticmethod
    def create_forma_pago(user: "AbstractUser", serializer: Any) -> Dict[str, Any]:
        """Crear nueva forma de pago usando serializer pero manteniendo validaciones personalizadas"""
        try:
            FormaPagoService.validate_permissions(user, "create")

            FormaPagoService.validate_required_fields(serializer.initial_data)
            FormaPagoService.validate_unique_description(
                serializer.initial_data["descripcion"]
            )

            es_credito = FormaPagoService.metodo_pago_dian_es_credito(serializer)
            if es_credito:
                plazos_data = FormaPagoService.obtener_plazos_para_guardado(serializer)
                if not plazos_data:
                    raise FormaPagoRequiredFieldError("plazos")
                FormaPagoService.validate_plazos(plazos_data)
            else:
                plazos_data = []

            if not serializer.is_valid():
                raise FormaPagoValidationError(serializer.errors)

            forma_pago = serializer.save()

            for plazo_data in plazos_data:
                FormaDePagoPlazo.objects.create(
                    forma_de_pago=forma_pago,
                    plazo=plazo_data["dias"],
                    porcentaje_valor=plazo_data["porc_valor"],
                    porcentaje_iva=plazo_data["porc_iva"],
                )

            response_serializer = FormaDePagoSerializer(forma_pago)
            response_data = response_serializer.data

            return {
                "message": "Forma de pago creada exitosamente",
                "data": response_data,
            }

        except (
            FormaPagoPermissionError,
            FormaPagoRequiredFieldError,
            FormaPagoAlreadyExistsError,
            FormaPagoCreateError,
            FormaPagoPlazosError,
            FormaPagoValidationError,
        ):
            raise
        except Exception as e:
            raise FormaPagoCreateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def update_forma_pago(
        user: "AbstractUser", forma_de_pago: int, serializer: Any
    ) -> Dict[str, Any]:
        """Actualizar forma de pago existente usando serializer pero manteniendo validaciones personalizadas"""
        try:
            FormaPagoService.validate_permissions(user, "update")

            FormaPagoService.validate_required_fields(serializer.initial_data)
            FormaPagoService.validate_unique_description(
                serializer.initial_data["descripcion"], exclude_id=forma_de_pago
            )

            es_credito = FormaPagoService.metodo_pago_dian_es_credito(serializer)
            if es_credito:
                plazos_data = FormaPagoService.obtener_plazos_para_guardado(serializer)
                if not plazos_data:
                    raise FormaPagoRequiredFieldError("plazos")
                FormaPagoService.validate_plazos(plazos_data)
            else:
                plazos_data = []

            if not serializer.is_valid():
                raise FormaPagoValidationError(serializer.errors)

            forma_pago = serializer.save()

            forma_pago.plazos.all().delete()
            for plazo_data in plazos_data:
                FormaDePagoPlazo.objects.create(
                    forma_de_pago=forma_pago,
                    plazo=plazo_data["dias"],
                    porcentaje_valor=plazo_data["porc_valor"],
                    porcentaje_iva=plazo_data["porc_iva"],
                )

            response_serializer = FormaDePagoSerializer(forma_pago)
            response_data = response_serializer.data

            return {
                "message": "Forma de pago modificada exitosamente",
                "data": response_data,
            }

        except (
            FormaPagoPermissionError,
            FormaPagoRequiredFieldError,
            FormaPagoAlreadyExistsError,
            FormaPagoUpdateError,
            FormaPagoNotFoundError,
            FormaPagoPlazosError,
            FormaPagoValidationError,
        ):
            raise
        except Exception as e:
            raise FormaPagoUpdateError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def delete_forma_pago(user: "AbstractUser", forma_de_pago: int) -> Dict[str, Any]:
        """Eliminar forma de pago"""
        try:
            FormaPagoService.validate_permissions(user, "delete")

            try:
                forma_pago = FormaDePago.objects.get(id=forma_de_pago)
            except FormaDePago.DoesNotExist:
                raise FormaPagoNotFoundError()

            # Verificar si está en uso (documentos)
            if (
                hasattr(forma_pago, "formas_de_pago_documentos")
                and forma_pago.formas_de_pago_documentos.exists()
            ):
                raise FormaPagoInUseError()

            # Verificar si está en uso (tipo documentos)
            if (
                hasattr(forma_pago, "formas_de_pago")
                and forma_pago.formas_de_pago.exists()
            ):
                raise FormaPagoInUseError()

            forma_pago_data = {
                "id": forma_pago.id,
                "descripcion": forma_pago.descripcion,
            }

            forma_pago.delete()

            return {
                "message": "Forma de pago eliminada exitosamente",
                "data": forma_pago_data,
            }

        except (
            FormaPagoPermissionError,
            FormaPagoNotFoundError,
            FormaPagoInUseError,
        ):
            raise
        except Exception as e:
            raise FormaPagoDeleteError(
                mensaje=str(e), solucion="Verifique los datos e intente nuevamente"
            )

    @staticmethod
    def get_forma_pago_by_id(
        user: "AbstractUser", forma_de_pago: int
    ) -> Dict[str, Any]:
        """Obtener forma de pago por ID con validación de permisos"""
        try:
            FormaPagoService.validate_permissions(user, "read")

            try:
                forma_pago = FormaDePago.objects.get(id=forma_de_pago)
            except FormaDePago.DoesNotExist:
                raise FormaPagoNotFoundError()

            serializer = FormaDePagoSerializer(forma_pago)
            response_data = serializer.data

            return {"message": "Información de Forma de pago", "data": response_data}

        except (FormaPagoPermissionError, FormaPagoNotFoundError):
            raise
        except Exception:
            raise FormaPagoNotFoundError()

    @staticmethod
    def delete_all(request):
        """Eliminar todas las formas de pago usando el servicio genérico"""

        try:
            # Usar el servicio genérico
            result = DeleteAllService.delete_all_safe(
                model_class=FormaDePago,
                user=request.user,
                permission_name="inventory.delete_formadepago",
                model_name_plural="formas de pago",
                request=request,
            )

            return result

        except Exception as e:
            raise FormaPagoDeleteError(
                mensaje=str(e),
                solucion="Verifique que no haya formas de pago en uso e intente nuevamente",
            )
