"""Servicios para el modelo Domiciliario."""

from typing import TYPE_CHECKING, Any, Dict, Optional

from django.db import IntegrityError

from ewoa.common.errors.errores_domiciliario import (
    DomiciliarioAlreadyExistsError,
    DomiciliarioCreateError,
    DomiciliarioDeleteError,
    DomiciliarioInUseError,
    DomiciliarioNotFoundError,
    DomiciliarioPermissionError,
    DomiciliarioRequiredFieldError,
    DomiciliarioUpdateError,
    DomiciliarioValidationError,
)
from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.models.domiciliario import Domiciliario
from ewoa.common.serializers.domiciliario import DomiciliarioSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class DomiciliarioService:
    @staticmethod
    def _errores_desde_serializer(serializer_errors) -> list:
        """Convierte serializer.errors al envelope {code, message, solution, field}."""
        errors_list = []
        for field, error_messages in (serializer_errors or {}).items():
            messages = (
                error_messages
                if isinstance(error_messages, (list, tuple))
                else [error_messages]
            )
            for error_msg in messages:
                errors_list.append(
                    {
                        "code": "DOMIC_010",
                        "message": str(error_msg),
                        "solution": "Corrija el campo e intente de nuevo",
                        "field": field,
                    }
                )
        return errors_list

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        if not user.is_authenticated:
            raise DomiciliarioPermissionError()
        permission_map = {
            "create": "common.add_domiciliario",
            "read": "common.view_domiciliario",
            "update": "common.change_domiciliario",
            "delete": "common.delete_domiciliario",
        }
        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)
        if not user.has_perm(permission):
            raise DomiciliarioPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        for field in ("nombre", "activo"):
            if field not in data or data[field] is None or data[field] == "":
                raise DomiciliarioRequiredFieldError(campo=field)

    @staticmethod
    def validate_unique_nombre(nombre: str, exclude_id: Optional[int] = None) -> None:
        qs = Domiciliario.objects.filter(nombre__iexact=nombre)
        if exclude_id:
            qs = qs.exclude(id=exclude_id)
        if qs.exists():
            raise DomiciliarioAlreadyExistsError(nombre=nombre)

    @staticmethod
    def create_domiciliario(
        user: "AbstractUser", serializer: DomiciliarioSerializer
    ) -> Dict[str, Any]:
        try:
            DomiciliarioService.validate_permissions(user, "create")
            data = dict(serializer.initial_data)
            if "activo" not in data:
                data["activo"] = True
            DomiciliarioService.validate_required_fields(data)
            DomiciliarioService.validate_unique_nombre(data.get("nombre"))
            if not serializer.is_valid():
                raise DomiciliarioValidationError(
                    errors=DomiciliarioService._errores_desde_serializer(
                        serializer.errors
                    )
                )
            try:
                instance = serializer.save()
            except IntegrityError as exc:
                raise DomiciliarioAlreadyExistsError(nombre=data.get("nombre")) from exc
            if instance.activo is None:
                instance.activo = True
                instance.save(update_fields=["activo"])
            return {
                "message": "Domiciliario creado exitosamente",
                "data": DomiciliarioSerializer(instance).data,
            }
        except (
            DomiciliarioPermissionError,
            DomiciliarioRequiredFieldError,
            DomiciliarioAlreadyExistsError,
            DomiciliarioValidationError,
        ):
            raise
        except Exception as e:
            raise DomiciliarioCreateError(mensaje=str(e)) from e

    @staticmethod
    def update_domiciliario(
        user: "AbstractUser", serializer: DomiciliarioSerializer
    ) -> Dict[str, Any]:
        try:
            DomiciliarioService.validate_permissions(user, "update")
            if not hasattr(serializer, "instance") or serializer.instance is None:
                raise DomiciliarioNotFoundError()
            nombre = serializer.initial_data.get("nombre")
            if nombre:
                DomiciliarioService.validate_unique_nombre(
                    nombre, exclude_id=serializer.instance.id
                )
            if not serializer.is_valid():
                raise DomiciliarioValidationError(
                    errors=DomiciliarioService._errores_desde_serializer(
                        serializer.errors
                    )
                )
            try:
                instance = serializer.save()
            except IntegrityError as exc:
                raise DomiciliarioAlreadyExistsError(nombre=nombre) from exc
            return {
                "message": "Domiciliario modificado exitosamente",
                "data": DomiciliarioSerializer(instance).data,
            }
        except (
            DomiciliarioPermissionError,
            DomiciliarioAlreadyExistsError,
            DomiciliarioNotFoundError,
            DomiciliarioValidationError,
        ):
            raise
        except Exception as e:
            raise DomiciliarioUpdateError(mensaje=str(e)) from e

    @staticmethod
    def delete_domiciliario(user: "AbstractUser", pk: int) -> Dict[str, Any]:
        try:
            DomiciliarioService.validate_permissions(user, "delete")
            try:
                instance = Domiciliario.objects.get(id=pk)
            except Domiciliario.DoesNotExist as exc:
                raise DomiciliarioNotFoundError(domiciliario_id=pk) from exc
            if (
                hasattr(instance, "documentos_domicilio")
                and instance.documentos_domicilio.exists()
            ):
                raise DomiciliarioInUseError()
            instance.delete()
            return {"message": "Domiciliario eliminado exitosamente"}
        except (
            DomiciliarioPermissionError,
            DomiciliarioNotFoundError,
            DomiciliarioInUseError,
        ):
            raise
        except Exception as e:
            raise DomiciliarioDeleteError(mensaje=str(e)) from e
