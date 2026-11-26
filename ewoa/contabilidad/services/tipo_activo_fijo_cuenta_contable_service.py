"""Servicios — tipos de activo fijo / cuentas contables (HU-AF-05)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContableDatoRequeridoError,
    TipoActivoFijoCuentaContableEnUsoError,
    TipoActivoFijoCuentaContableExistenteError,
    TipoActivoFijoCuentaContableNoEncontradaError,
    TipoActivoFijoCuentaContablePermissionError,
    TipoActivoFijoInactivoError,
    TipoActivoFijoNoEncontradoError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.models.tipo_activo_fijo_cuenta_contable import (
    TipoActivoFijoCuentaContable,
)


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise TipoActivoFijoCuentaContableDatoRequeridoError(field=campo)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.view_tipoactivofijocuentacontable"
    ):
        raise TipoActivoFijoCuentaContablePermissionError(action="consultar")


def _obtener_tipo_activo_fijo(tipo_id: Any) -> ReglaDepreciacionActivoFijo:
    if tipo_id in (None, ""):
        raise TipoActivoFijoCuentaContableDatoRequeridoError(field="tipo_activo_fijo")
    if isinstance(tipo_id, bool):
        raise TipoActivoFijoNoEncontradoError()
    try:
        pk = int(tipo_id)
    except (TypeError, ValueError) as exc:
        raise TipoActivoFijoNoEncontradoError() from exc

    tipo = ReglaDepreciacionActivoFijo.objects.filter(pk=pk).first()
    if tipo is None:
        raise TipoActivoFijoNoEncontradoError()
    if not tipo.activo:
        raise TipoActivoFijoInactivoError()
    return tipo


def _obtener_cuenta_contable(cuenta_id: Any, *, field: str) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise TipoActivoFijoCuentaContableDatoRequeridoError(field=field)
    try:
        pk = int(cuenta_id)
    except (TypeError, ValueError) as exc:
        raise PlanDeCuentasNoEncontradaError() from exc

    cuenta = PlanDeCuentas.objects.filter(pk=pk).first()
    if cuenta is None:
        raise PlanDeCuentasNoEncontradaError()
    if not cuenta.activo:
        raise PlanDeCuentasInactivaError()
    if not cuenta.es_tipo_detalle:
        raise PlanDeCuentasTipoMovimientoRequeridaError()
    return cuenta


def _validar_unicidad(
    tipo_activo_fijo: ReglaDepreciacionActivoFijo,
    *,
    exclude_id: int | None = None,
) -> None:
    qs = TipoActivoFijoCuentaContable.objects.filter(tipo_activo_fijo=tipo_activo_fijo)
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    if qs.exists():
        raise TipoActivoFijoCuentaContableExistenteError()


def _cargar_con_relaciones(registro_id: int) -> TipoActivoFijoCuentaContable:
    return TipoActivoFijoCuentaContable.objects.select_related(
        "tipo_activo_fijo",
        "cuenta_contable_activo",
        "cuenta_contable_iva",
    ).get(pk=registro_id)


def _obtener_registro(registro_id: int) -> TipoActivoFijoCuentaContable:
    registro = (
        TipoActivoFijoCuentaContable.objects.select_related(
            "tipo_activo_fijo",
            "cuenta_contable_activo",
            "cuenta_contable_iva",
        )
        .filter(pk=registro_id)
        .first()
    )
    if registro is None:
        raise TipoActivoFijoCuentaContableNoEncontradaError()
    return registro


class TipoActivoFijoCuentaContableService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def queryset_listado():
        return TipoActivoFijoCuentaContable.objects.select_related(
            "tipo_activo_fijo",
            "cuenta_contable_activo",
            "cuenta_contable_iva",
        )

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> TipoActivoFijoCuentaContable:
        _validar_permiso_ver(user)
        return _obtener_registro(registro_id)

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> TipoActivoFijoCuentaContable:
        if validar_permiso and (
            user is None
            or not user.has_perm("contabilidad.add_tipoactivofijocuentacontable")
        ):
            raise TipoActivoFijoCuentaContablePermissionError()

        for campo in (
            "tipo_activo_fijo",
            "cuenta_contable_activo",
            "cuenta_contable_iva",
        ):
            _campo_requerido(payload, campo)

        tipo = _obtener_tipo_activo_fijo(payload["tipo_activo_fijo"])
        cuenta_activo = _obtener_cuenta_contable(
            payload["cuenta_contable_activo"],
            field="cuenta_contable_activo",
        )
        cuenta_iva = _obtener_cuenta_contable(
            payload["cuenta_contable_iva"],
            field="cuenta_contable_iva",
        )
        _validar_unicidad(tipo)

        try:
            registro = TipoActivoFijoCuentaContable.objects.create(
                tipo_activo_fijo=tipo,
                cuenta_contable_activo=cuenta_activo,
                cuenta_contable_iva=cuenta_iva,
            )
        except IntegrityError as exc:
            raise TipoActivoFijoCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> TipoActivoFijoCuentaContable:
        if user is None or not user.has_perm(
            "contabilidad.change_tipoactivofijocuentacontable"
        ):
            raise TipoActivoFijoCuentaContablePermissionError(action="modificar")

        registro = _obtener_registro(registro_id)
        update_fields: list[str] = []

        if "cuenta_contable_activo" in payload:
            registro.cuenta_contable_activo = _obtener_cuenta_contable(
                payload["cuenta_contable_activo"],
                field="cuenta_contable_activo",
            )
            update_fields.append("cuenta_contable_activo")

        if "cuenta_contable_iva" in payload:
            registro.cuenta_contable_iva = _obtener_cuenta_contable(
                payload["cuenta_contable_iva"],
                field="cuenta_contable_iva",
            )
            update_fields.append("cuenta_contable_iva")

        if not update_fields:
            return _cargar_con_relaciones(registro.pk)

        update_fields.append("updated_at")
        try:
            registro.save(update_fields=update_fields)
        except IntegrityError as exc:
            raise TipoActivoFijoCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser | None,
        registro: TipoActivoFijoCuentaContable,
    ) -> None:
        if user is None or not user.has_perm(
            "contabilidad.delete_tipoactivofijocuentacontable"
        ):
            raise TipoActivoFijoCuentaContablePermissionError(action="eliminar")

        if TipoActivoFijoCuentaContableService._registro_en_uso(registro):
            raise TipoActivoFijoCuentaContableEnUsoError()

        registro.delete()

    @staticmethod
    def _registro_en_uso(registro: TipoActivoFijoCuentaContable) -> bool:
        for relacion in TipoActivoFijoCuentaContable._meta.related_objects:
            manager = getattr(registro, relacion.get_accessor_name(), None)
            if manager is not None and manager.exists():
                return True
        return False

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_tipoactivofijocuentacontable"):
            raise TipoActivoFijoCuentaContablePermissionError(action="eliminar")

        if not TipoActivoFijoCuentaContable.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = 0
        no_eliminados = 0
        for registro in TipoActivoFijoCuentaContable.objects.all().iterator():
            if TipoActivoFijoCuentaContableService._registro_en_uso(registro):
                no_eliminados += 1
                continue
            registro.delete()
            eliminados += 1
        return {"eliminados": eliminados, "no_eliminados": no_eliminados}
