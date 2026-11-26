"""Servicios de negocio — cuentas con base (tenant)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_cuenta_base import (
    CuentaBaseDatoRequeridoError,
    CuentaBaseDatosInvalidosError,
    CuentaBaseExistenteError,
    CuentaBaseNoEncontradaError,
    CuentaBasePermissionError,
)
from ewoa.contabilidad.models.cuenta_base_retencion import (
    CuentaBaseRetencion,
    TipoCuentaBaseRetencionChoices,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.serializers.cuenta_base import CuentaBaseRetencionSerializer
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.utils.date_utils import safe_parse_date

_TIPOS_VALIDOS = {choice.value for choice in TipoCuentaBaseRetencionChoices}
_CAMPOS_REQUERIDOS_CREAR = (
    "cuenta_contable",
    "tipo",
    "fecha",
    "base",
    "porcentaje",
)
_CAMPOS_REQUERIDOS_MODIFICAR = (
    "cuenta_contable",
    "tipo",
    "fecha",
    "base",
    "porcentaje",
)

PERMISO_CONSULTAR = "contabilidad.view_cuentabaseretencion"


def _campo_presente(payload: dict, campo: str) -> bool:
    return campo in payload and payload[campo] not in (None, "")


def _validar_permiso_adicionar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.add_cuentabaseretencion"):
        raise CuentaBasePermissionError(action="adicionar")


def _validar_permiso_modificar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.change_cuentabaseretencion"):
        raise CuentaBasePermissionError(action="modificar")


def _validar_permiso_eliminar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.delete_cuentabaseretencion"):
        raise CuentaBasePermissionError(action="eliminar")


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(PERMISO_CONSULTAR):
        raise CuentaBasePermissionError(action="ver")


def _parse_fecha(valor: Any) -> date:
    if isinstance(valor, date) and not isinstance(valor, datetime):
        return valor
    if isinstance(valor, datetime):
        return valor.date()
    try:
        return safe_parse_date(valor)
    except (ValueError, TypeError) as exc:
        raise CuentaBaseDatosInvalidosError(
            "El campo fecha no tiene un formato válido.",
            field="fecha",
        ) from exc


def _parse_decimal(valor: Any, campo: str) -> Decimal:
    if isinstance(valor, bool):
        raise CuentaBaseDatosInvalidosError(
            f"El campo {campo} no es válido.",
            field=campo,
        )
    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise CuentaBaseDatosInvalidosError(
            f"El campo {campo} no es válido.",
            field=campo,
        ) from exc


def _parse_tipo(valor: Any) -> int:
    if isinstance(valor, bool):
        raise CuentaBaseDatosInvalidosError(
            "El campo tipo no es válido.",
            field="tipo",
        )
    try:
        tipo = int(valor)
    except (TypeError, ValueError) as exc:
        raise CuentaBaseDatosInvalidosError(
            "El campo tipo no es válido.",
            field="tipo",
        ) from exc
    if tipo not in _TIPOS_VALIDOS:
        raise CuentaBaseDatosInvalidosError(
            "El tipo debe ser 1, 2, 3 o 4.",
            field="tipo",
        )
    return tipo


def _obtener_cuenta_contable(cuenta_id: Any) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise CuentaBaseDatoRequeridoError(field="cuenta_contable")
    return PlanDeCuentasService.resolver_cuenta_detalle_activa(cuenta_id)


def _validar_cuenta_contable_unica(
    cuenta_contable_id: int,
    *,
    excluir_id: int | None = None,
) -> None:
    qs = CuentaBaseRetencion.objects.filter(cuenta_contable_id=cuenta_contable_id)
    if excluir_id is not None:
        qs = qs.exclude(pk=excluir_id)
    if qs.exists():
        raise CuentaBaseExistenteError()


def _serializar(registro: CuentaBaseRetencion) -> dict:
    return CuentaBaseRetencionSerializer(registro).data


class CuentaBaseRetencionService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def listar(user: AbstractUser) -> dict:
        _validar_permiso_ver(user)
        registros = CuentaBaseRetencion.objects.select_related(
            "cuenta_contable"
        ).order_by(
            "cuenta_contable__cuenta_contable",
            "tipo",
            "-fecha",
        )
        return {
            "message": "Cuentas con base",
            "data": CuentaBaseRetencionSerializer(registros, many=True).data,
        }

    @staticmethod
    def obtener_por_id(user: AbstractUser, registro_id: int) -> dict:
        _validar_permiso_ver(user)
        registro = (
            CuentaBaseRetencion.objects.select_related("cuenta_contable")
            .filter(pk=registro_id)
            .first()
        )
        if registro is None:
            raise CuentaBaseNoEncontradaError()
        return {
            "message": "Cuenta con base",
            "data": _serializar(registro),
        }

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser,
        payload: dict,
    ) -> CuentaBaseRetencion:
        _validar_permiso_adicionar(user)

        for campo in _CAMPOS_REQUERIDOS_CREAR:
            if not _campo_presente(payload, campo):
                raise CuentaBaseDatoRequeridoError(field=campo)

        cuenta_contable = _obtener_cuenta_contable(payload.get("cuenta_contable"))
        tipo = _parse_tipo(payload.get("tipo"))
        fecha = _parse_fecha(payload.get("fecha"))
        base = _parse_decimal(payload.get("base"), "base")
        porcentaje = _parse_decimal(payload.get("porcentaje"), "porcentaje")

        if porcentaje <= 0:
            raise CuentaBaseDatosInvalidosError(
                "El porcentaje debe ser mayor a cero.",
                field="porcentaje",
            )

        _validar_cuenta_contable_unica(cuenta_contable.pk)

        try:
            return CuentaBaseRetencion.objects.create(
                cuenta_contable=cuenta_contable,
                tipo=tipo,
                fecha=fecha,
                monto_minimo=base,
                porcentaje=porcentaje,
            )
        except IntegrityError as exc:
            raise CuentaBaseExistenteError() from exc

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser,
        registro: CuentaBaseRetencion,
        payload: dict,
    ) -> CuentaBaseRetencion:
        _validar_permiso_modificar(user)

        for campo in _CAMPOS_REQUERIDOS_MODIFICAR:
            if not _campo_presente(payload, campo):
                raise CuentaBaseDatoRequeridoError(field=campo)

        cuenta_contable = _obtener_cuenta_contable(payload.get("cuenta_contable"))
        tipo = _parse_tipo(payload.get("tipo"))
        fecha = _parse_fecha(payload.get("fecha"))
        base = _parse_decimal(payload.get("base"), "base")
        porcentaje = _parse_decimal(payload.get("porcentaje"), "porcentaje")

        if porcentaje <= 0:
            raise CuentaBaseDatosInvalidosError(
                "El porcentaje debe ser mayor a cero.",
                field="porcentaje",
            )

        _validar_cuenta_contable_unica(
            cuenta_contable.pk,
            excluir_id=registro.pk,
        )

        registro.cuenta_contable = cuenta_contable
        registro.tipo = tipo
        registro.fecha = fecha
        registro.monto_minimo = base
        registro.porcentaje = porcentaje

        try:
            registro.save(
                update_fields=[
                    "cuenta_contable",
                    "tipo",
                    "fecha",
                    "monto_minimo",
                    "porcentaje",
                    "updated_at",
                ]
            )
        except IntegrityError as exc:
            raise CuentaBaseExistenteError() from exc

        return registro

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser,
        registro: CuentaBaseRetencion,
    ) -> None:
        _validar_permiso_eliminar(user)
        registro.delete()

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        _validar_permiso_eliminar(user)

        if not CuentaBaseRetencion.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = CuentaBaseRetencion.objects.count()
        CuentaBaseRetencion.objects.all().delete()
        return {"eliminados": eliminados, "no_eliminados": 0}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = CuentaBaseRetencionService.eliminar_todos(user=request.user)
        return {
            "message": "Cuentas con base eliminadas exitosamente",
            "data": resultado,
        }
