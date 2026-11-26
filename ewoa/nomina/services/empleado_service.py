"""Servicio de hoja de vida de empleado y propagación a tercero."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any, Mapping

from django.db import IntegrityError

from ewoa.common.models.tercero import Tercero
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import (
    NominaDuplicateError,
    NominaInUseError,
    NominaNotFoundError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.nomina.models import Empleado
from ewoa.nomina.utils.s3_nomina import (
    delete_nomina_archivo_from_s3,
    is_base64_image,
    is_s3_key,
    upload_empleado_foto_base64_to_s3,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

PERMISO_POR_ACCION = {
    "create": "nomina.add_empleado",
    "read": "nomina.view_empleado",
    "update": "nomina.change_empleado",
    "delete": "nomina.delete_empleado",
}


class EmpleadoService:
    bulk_delete_method = "eliminar"

    @staticmethod
    def compute_nombre_completo(
        apellido1: str | None,
        apellido2: str | None,
        nombre1: str | None,
        nombre2: str | None,
    ) -> str:
        return " ".join(filter(None, [apellido1, apellido2, nombre1, nombre2]))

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
    def normalizar_identificacion(identificacion: str) -> str:
        return str(identificacion or "").strip().replace(".", "").replace(",", "")

    @classmethod
    def _validar_identificacion_unica(
        cls, identificacion: str, exclude_id: int | None = None
    ) -> None:
        qs = Empleado.objects.filter(identificacion=identificacion)
        if exclude_id is not None:
            qs = qs.exclude(pk=exclude_id)
        if qs.exists():
            raise NominaDuplicateError(
                field="identificacion",
                message="Ya existe un empleado con esa identificación.",
            )

    @classmethod
    def _validar_fechas(
        cls, data: Mapping[str, Any], instance: Empleado | None = None
    ) -> None:
        # Key present with null = explicit clear; only fall back when key is absent.
        if "fecha_nacimiento" in data:
            nacimiento = data["fecha_nacimiento"]
        elif instance is not None:
            nacimiento = instance.fecha_nacimiento
        else:
            nacimiento = None

        if "fecha_expedicion_documento" in data:
            expedicion = data["fecha_expedicion_documento"]
        elif instance is not None:
            expedicion = instance.fecha_expedicion_documento
        else:
            expedicion = None

        if nacimiento and nacimiento > date.today():
            raise NominaValidationError(
                "La fecha de nacimiento no puede ser futura.",
                field="fecha_nacimiento",
            )
        if nacimiento and expedicion and expedicion < nacimiento:
            raise NominaValidationError(
                "La fecha de expedición no puede ser anterior a la fecha de nacimiento.",
                field="fecha_expedicion_documento",
            )

    @classmethod
    def _aplicar_nombre_completo(cls, data: dict[str, Any]) -> None:
        data["nombre_completo"] = cls.compute_nombre_completo(
            data.get("apellido1"),
            data.get("apellido2"),
            data.get("nombre1"),
            data.get("nombre2"),
        )

    @classmethod
    def _propagar_tercero(cls, empleado: Empleado) -> Tercero:
        identificacion = empleado.identificacion
        tipo = empleado.tipo_identificacion
        qs = Tercero.objects.filter(identificacion=identificacion)
        tercero = qs.filter(tipo_identificacion=tipo).first() or qs.first()
        if tercero is None:
            tercero = Tercero(
                identificacion=identificacion,
                tipo_identificacion=tipo,
                descripcion=empleado.nombre_completo or identificacion,
            )
        tercero.tipo_identificacion = tipo
        tercero.identificacion = identificacion
        tercero.nombre_1 = empleado.nombre1 or None
        tercero.nombre_2 = empleado.nombre2 or None
        tercero.apellido_1 = empleado.apellido1 or None
        tercero.apellido_2 = empleado.apellido2 or None
        if empleado.direccion:
            tercero.direccion = empleado.direccion
        if empleado.ciudad_residencia_id:
            tercero.ciudad = empleado.ciudad_residencia
        try:
            tercero.save()
        except IntegrityError as exc:
            raise NominaValidationError(
                "No fue posible sincronizar el tercero con los datos del empleado",
                field="tercero",
            ) from exc
        return tercero

    @classmethod
    def _aplicar_foto(
        cls,
        user: "AbstractUser",
        empleado: Empleado,
        foto_raw: Any,
        *,
        foto_anterior: str | None = None,
    ) -> None:
        if foto_raw in (None, ""):
            if foto_anterior and is_s3_key(foto_anterior):
                delete_nomina_archivo_from_s3(foto_anterior)
            empleado.foto = None
            empleado.save(update_fields=["foto", "updated_at"])
            return
        if is_s3_key(str(foto_raw)):
            empleado.foto = str(foto_raw)
            empleado.save(update_fields=["foto", "updated_at"])
            return
        if is_base64_image(str(foto_raw)):
            s3_key = upload_empleado_foto_base64_to_s3(
                foto_base64=str(foto_raw),
                user=user,
                empleado_id=empleado.pk,
            )
            empleado.foto = s3_key or str(foto_raw)
            empleado.save(update_fields=["foto", "updated_at"])
            if foto_anterior and is_s3_key(foto_anterior) and s3_key:
                delete_nomina_archivo_from_s3(foto_anterior)
            return
        raise NominaValidationError(
            "La foto del empleado no es válida.",
            field="foto",
        )

    @classmethod
    @atomic_tenant
    def crear(cls, user: "AbstractUser", data: Mapping[str, Any]) -> Empleado:
        cls.validar_permisos(user, "create")
        payload = dict(data)
        foto_raw = payload.pop("foto", None)
        identificacion = payload.get("identificacion")
        if not identificacion:
            raise NominaRequiredFieldError("identificacion")
        if not payload.get("nombre1"):
            raise NominaRequiredFieldError("nombre1")
        if not payload.get("apellido1"):
            raise NominaRequiredFieldError("apellido1")
        if not payload.get("tipo_identificacion"):
            raise NominaRequiredFieldError("tipo_identificacion")
        payload["identificacion"] = cls.normalizar_identificacion(identificacion)
        cls._validar_identificacion_unica(payload["identificacion"])
        cls._validar_fechas(payload)
        cls._aplicar_nombre_completo(payload)
        empleado = Empleado.objects.create(**payload)
        if foto_raw is not None:
            cls._aplicar_foto(user, empleado, foto_raw)
        tercero = cls._propagar_tercero(empleado)
        empleado.tercero = tercero
        empleado.save(update_fields=["tercero", "updated_at"])
        return empleado

    @classmethod
    @atomic_tenant
    def actualizar(
        cls,
        user: "AbstractUser",
        empleado_id: int,
        data: Mapping[str, Any],
        *,
        partial: bool = False,
    ) -> Empleado:
        cls.validar_permisos(user, "update")
        try:
            empleado = Empleado.objects.select_for_update().get(pk=empleado_id)
        except Empleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado"
            ) from exc

        payload = dict(data)
        foto_presente = "foto" in payload
        foto_raw = payload.pop("foto", None) if foto_presente else None
        foto_anterior = empleado.foto if foto_presente else None
        if "identificacion" in payload or not partial:
            identificacion = payload.get("identificacion", empleado.identificacion)
            if not identificacion:
                raise NominaRequiredFieldError("identificacion")
            payload["identificacion"] = cls.normalizar_identificacion(identificacion)
            cls._validar_identificacion_unica(
                payload["identificacion"], exclude_id=empleado.pk
            )

        cls._validar_fechas(payload, instance=empleado)

        for campo, valor in payload.items():
            setattr(empleado, campo, valor)

        empleado.nombre_completo = cls.compute_nombre_completo(
            empleado.apellido1,
            empleado.apellido2,
            empleado.nombre1,
            empleado.nombre2,
        )
        empleado.save()
        if foto_presente:
            cls._aplicar_foto(user, empleado, foto_raw, foto_anterior=foto_anterior)
        tercero = cls._propagar_tercero(empleado)
        if empleado.tercero_id != tercero.pk:
            empleado.tercero = tercero
            empleado.save(update_fields=["tercero", "updated_at"])
        return empleado

    @classmethod
    def eliminar(cls, user: "AbstractUser", empleado_id: int) -> None:
        cls.validar_permisos(user, "delete")
        try:
            empleado = Empleado.objects.get(pk=empleado_id)
        except Empleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado"
            ) from exc
        if empleado.contratos.exists():
            raise NominaInUseError(
                "No se puede eliminar el empleado porque tiene contratos asociados"
            )
        empleado.delete()
