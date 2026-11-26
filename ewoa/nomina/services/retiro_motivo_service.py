"""CRUD de motivos de retiro (catálogo sync + altas del tenant)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from django.db import IntegrityError, transaction

from ewoa.nomina.errors.errores_nomina import (
    NominaDuplicateError,
    NominaInUseError,
    NominaNotFoundError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.nomina.models import RetiroMotivo

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

PERMISO_POR_ACCION = {
    "create": "nomina.add_retiromotivo",
    "read": "nomina.view_retiromotivo",
    "update": "nomina.change_retiromotivo",
    "delete": "nomina.delete_retiromotivo",
}


class RetiroMotivoService:
    bulk_delete_method = "eliminar"

    @staticmethod
    def validar_permisos(user: "AbstractUser", accion: str) -> None:
        if not user.is_authenticated:
            raise NominaPermissionError()
        permiso = PERMISO_POR_ACCION.get(accion)
        if not permiso:
            raise NominaValidationError(f"La acción '{accion}' no es válida.")
        if not user.has_perm(permiso):
            raise NominaPermissionError()

    @staticmethod
    def _validar_descripcion_unica(
        descripcion: str, exclude_id: int | None = None
    ) -> None:
        qs = RetiroMotivo.objects.filter(descripcion=descripcion)
        if exclude_id is not None:
            qs = qs.exclude(pk=exclude_id)
        if qs.exists():
            raise NominaDuplicateError(
                field="descripcion",
                message="Ya existe un motivo de retiro con esa descripción",
            )

    @classmethod
    def crear(cls, user: "AbstractUser", data: Mapping[str, Any]) -> RetiroMotivo:
        cls.validar_permisos(user, "create")
        payload = dict(data)
        payload.pop("uuid", None)
        descripcion = (payload.get("descripcion") or "").strip()
        if not descripcion:
            raise NominaRequiredFieldError("descripcion")
        payload["descripcion"] = descripcion
        cls._validar_descripcion_unica(descripcion)
        try:
            return RetiroMotivo.objects.create(**payload)
        except IntegrityError as exc:
            raise NominaDuplicateError(
                field="descripcion",
                message="Ya existe un motivo de retiro con esa descripción",
            ) from exc

    @classmethod
    def actualizar(
        cls,
        user: "AbstractUser",
        motivo_id: int,
        data: Mapping[str, Any],
    ) -> RetiroMotivo:
        cls.validar_permisos(user, "update")
        try:
            motivo = RetiroMotivo.objects.get(pk=motivo_id)
        except RetiroMotivo.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Motivo de retiro no encontrado", field="retiro_motivo"
            ) from exc
        payload = dict(data)
        payload.pop("uuid", None)
        if "descripcion" in payload:
            descripcion = (payload.get("descripcion") or "").strip()
            if not descripcion:
                raise NominaRequiredFieldError("descripcion")
            payload["descripcion"] = descripcion
            cls._validar_descripcion_unica(descripcion, exclude_id=motivo.pk)
        for campo, valor in payload.items():
            setattr(motivo, campo, valor)
        with transaction.atomic():
            try:
                motivo.save()
            except IntegrityError as exc:
                raise NominaDuplicateError(
                    field="descripcion",
                    message="Ya existe un motivo de retiro con esa descripción",
                ) from exc
        return motivo

    @classmethod
    def eliminar(cls, user: "AbstractUser", motivo_id: int) -> None:
        cls.validar_permisos(user, "delete")
        try:
            motivo = RetiroMotivo.objects.get(pk=motivo_id)
        except RetiroMotivo.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Motivo de retiro no encontrado", field="retiro_motivo"
            ) from exc
        if motivo.contratos.exists():
            raise NominaInUseError(
                "No se puede eliminar el motivo porque está asociado a contratos"
            )
        motivo.delete()
