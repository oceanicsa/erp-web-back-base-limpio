"""Servicios — cuentas bancarias / caja / cuentas contables."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContableDatoRequeridoError,
    CuentaBancariaCajaCuentaContableEnUsoError,
    CuentaBancariaCajaCuentaContableExistenteError,
    CuentaBancariaCajaCuentaContableNoEncontradaError,
    CuentaBancariaCajaCuentaContablePermissionError,
    CuentaBancariaCajaInactivaError,
    CuentaBancariaCajaNoEncontradaError,
)
from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.cxc.models import CuentaBancariaCaja


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise CuentaBancariaCajaCuentaContableDatoRequeridoError(field=campo)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.view_cuentabancariacajacuentacontable"
    ):
        raise CuentaBancariaCajaCuentaContablePermissionError(action="consultar")


def _obtener_cuenta_bancaria_caja(cuenta_id: Any) -> CuentaBancariaCaja:
    if cuenta_id in (None, ""):
        raise CuentaBancariaCajaCuentaContableDatoRequeridoError(
            field="cuenta_bancaria_caja"
        )
    if isinstance(cuenta_id, bool):
        raise CuentaBancariaCajaNoEncontradaError()
    try:
        pk = int(cuenta_id)
    except (TypeError, ValueError) as exc:
        raise CuentaBancariaCajaNoEncontradaError() from exc

    cuenta = CuentaBancariaCaja.objects.filter(pk=pk).first()
    if cuenta is None:
        raise CuentaBancariaCajaNoEncontradaError()
    if not cuenta.activo:
        raise CuentaBancariaCajaInactivaError()
    return cuenta


def _obtener_cuenta_contable(cuenta_id: Any) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise CuentaBancariaCajaCuentaContableDatoRequeridoError(
            field="cuenta_contable"
        )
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


def _cargar_con_relaciones(registro_id: int) -> CuentaBancariaCajaCuentaContable:
    return CuentaBancariaCajaCuentaContable.objects.select_related(
        "cuenta_bancaria_caja__banco_caja",
        "cuenta_contable",
    ).get(pk=registro_id)


def _obtener_registro(registro_id: int) -> CuentaBancariaCajaCuentaContable:
    registro = (
        CuentaBancariaCajaCuentaContable.objects.select_related(
            "cuenta_bancaria_caja__banco_caja",
            "cuenta_contable",
        )
        .filter(pk=registro_id)
        .first()
    )
    if registro is None:
        raise CuentaBancariaCajaCuentaContableNoEncontradaError()
    return registro


class CuentaBancariaCajaCuentaContableService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def obtener(
        user: AbstractUser, registro_id: int
    ) -> CuentaBancariaCajaCuentaContable:
        _validar_permiso_ver(user)
        return _obtener_registro(registro_id)

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> CuentaBancariaCajaCuentaContable:
        if validar_permiso and (
            user is None
            or not user.has_perm("contabilidad.add_cuentabancariacajacuentacontable")
        ):
            raise CuentaBancariaCajaCuentaContablePermissionError()

        for campo in ("cuenta_bancaria_caja", "cuenta_contable"):
            _campo_requerido(payload, campo)

        cuenta_bancaria_caja = _obtener_cuenta_bancaria_caja(
            payload["cuenta_bancaria_caja"]
        )
        cuenta_contable = _obtener_cuenta_contable(payload["cuenta_contable"])

        if CuentaBancariaCajaCuentaContable.objects.filter(
            cuenta_bancaria_caja=cuenta_bancaria_caja
        ).exists():
            raise CuentaBancariaCajaCuentaContableExistenteError()

        try:
            registro = CuentaBancariaCajaCuentaContable.objects.create(
                cuenta_bancaria_caja=cuenta_bancaria_caja,
                cuenta_contable=cuenta_contable,
            )
        except IntegrityError as exc:
            raise CuentaBancariaCajaCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> CuentaBancariaCajaCuentaContable:
        if user is None or not user.has_perm(
            "contabilidad.change_cuentabancariacajacuentacontable"
        ):
            raise CuentaBancariaCajaCuentaContablePermissionError(action="modificar")

        registro = _obtener_registro(registro_id)

        update_fields: list[str] = []

        if "cuenta_contable" in payload:
            registro.cuenta_contable = _obtener_cuenta_contable(
                payload["cuenta_contable"]
            )
            update_fields.append("cuenta_contable")

        if not update_fields:
            return _cargar_con_relaciones(registro.pk)

        update_fields.append("updated_at")
        try:
            registro.save(update_fields=update_fields)
        except IntegrityError as exc:
            raise CuentaBancariaCajaCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser | None,
        registro: CuentaBancariaCajaCuentaContable,
    ) -> None:
        if user is None or not user.has_perm(
            "contabilidad.delete_cuentabancariacajacuentacontable"
        ):
            raise CuentaBancariaCajaCuentaContablePermissionError(action="eliminar")

        if CuentaBancariaCajaCuentaContableService._registro_en_uso(registro):
            raise CuentaBancariaCajaCuentaContableEnUsoError()

        registro.delete()

    @staticmethod
    def _registro_en_uso(registro: CuentaBancariaCajaCuentaContable) -> bool:
        for relacion in CuentaBancariaCajaCuentaContable._meta.related_objects:
            manager = getattr(registro, relacion.get_accessor_name(), None)
            if manager is not None and manager.exists():
                return True
        return False

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_cuentabancariacajacuentacontable"):
            raise CuentaBancariaCajaCuentaContablePermissionError(action="eliminar")

        if not CuentaBancariaCajaCuentaContable.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = 0
        no_eliminados = 0
        for registro in CuentaBancariaCajaCuentaContable.objects.all().iterator():
            if CuentaBancariaCajaCuentaContableService._registro_en_uso(registro):
                no_eliminados += 1
                continue
            registro.delete()
            eliminados += 1

        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = CuentaBancariaCajaCuentaContableService.eliminar_todos(
            user=request.user
        )
        return {
            "message": (
                "Las configuraciones de cuentas bancarias / caja se eliminaron "
                "correctamente"
            ),
            "data": resultado,
        }
