"""Servicios de negocio — reglas depreciación activo fijo (tenant)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_regla_depreciacion import (
    ReglaDepreciacionDatoRequeridoError,
    ReglaDepreciacionDatosInvalidosError,
    ReglaDepreciacionEnUsoError,
    ReglaDepreciacionExistenteError,
    ReglaDepreciacionNoEncontradaError,
    ReglaDepreciacionPermissionError,
)
from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.serializers.regla_depreciacion import (
    ReglaDepreciacionActivoFijoSerializer,
)
from ewoa.contabilidad.services.depreciacion_catalogo_service import (
    invalidar_cache_reglas_depreciacion,
)

_CAMPOS_REQUERIDOS_CREAR = (
    "codigo",
    "descripcion",
    "vida_util_meses",
    "coeficiente_anual",
)
_CAMPOS_REQUERIDOS_MODIFICAR = _CAMPOS_REQUERIDOS_CREAR
_PERMISO_CONSULTAR = "contabilidad.view_regladepreciacionactivofijo"


def _campo_presente(payload: dict, campo: str) -> bool:
    return campo in payload and payload[campo] not in (None, "")


def _validar_permiso_adicionar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.add_regladepreciacionactivofijo"
    ):
        raise ReglaDepreciacionPermissionError(action="adicionar")


def _validar_permiso_modificar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.change_regladepreciacionactivofijo"
    ):
        raise ReglaDepreciacionPermissionError(action="modificar")


def _validar_permiso_eliminar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.delete_regladepreciacionactivofijo"
    ):
        raise ReglaDepreciacionPermissionError(action="eliminar")


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(_PERMISO_CONSULTAR):
        raise ReglaDepreciacionPermissionError(action="ver")


def _normalizar_codigo(valor: Any, *, campo: str = "codigo") -> str:
    if valor in (None, ""):
        raise ReglaDepreciacionDatoRequeridoError(field=campo)
    codigo = str(valor).strip().upper()
    if not codigo:
        raise ReglaDepreciacionDatoRequeridoError(field=campo)
    return codigo


def _parse_entero_positivo(valor: Any, campo: str) -> int:
    if isinstance(valor, bool):
        raise ReglaDepreciacionDatosInvalidosError(
            f"El campo {campo} no es válido.",
            field=campo,
        )
    try:
        entero = int(valor)
    except (TypeError, ValueError) as exc:
        raise ReglaDepreciacionDatosInvalidosError(
            f"El campo {campo} no es válido.",
            field=campo,
        ) from exc
    if entero <= 0:
        raise ReglaDepreciacionDatosInvalidosError(
            f"El campo {campo} debe ser mayor a cero.",
            field=campo,
        )
    return entero


def _parse_decimal_no_negativo(valor: Any, campo: str) -> Decimal:
    if isinstance(valor, bool):
        raise ReglaDepreciacionDatosInvalidosError(
            f"El campo {campo} no es válido.",
            field=campo,
        )
    try:
        decimal = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ReglaDepreciacionDatosInvalidosError(
            f"El campo {campo} no es válido.",
            field=campo,
        ) from exc
    if decimal < 0:
        raise ReglaDepreciacionDatosInvalidosError(
            f"El campo {campo} no puede ser negativo.",
            field=campo,
        )
    return decimal


def _validar_metodos(permite_lineal: bool, permite_saldos: bool) -> None:
    if not permite_lineal and not permite_saldos:
        raise ReglaDepreciacionDatosInvalidosError(
            "Debe permitir al menos un método de depreciación.",
            field="permite_lineal",
        )


def _validar_codigo_unico(codigo: str, *, excluir_id: int | None = None) -> None:
    qs = ReglaDepreciacionActivoFijo.objects.filter(codigo=codigo)
    if excluir_id is not None:
        qs = qs.exclude(pk=excluir_id)
    if qs.exists():
        raise ReglaDepreciacionExistenteError()


def _payload_a_campos(payload: dict) -> dict[str, Any]:
    codigo = _normalizar_codigo(payload.get("codigo"))
    descripcion = str(payload.get("descripcion", "")).strip()
    if not descripcion:
        raise ReglaDepreciacionDatoRequeridoError(field="descripcion")

    vida_util_meses = _parse_entero_positivo(
        payload.get("vida_util_meses"),
        "vida_util_meses",
    )
    coeficiente_anual = _parse_decimal_no_negativo(
        payload.get("coeficiente_anual"),
        "coeficiente_anual",
    )
    permite_lineal = bool(payload.get("permite_lineal", True))
    permite_saldos = bool(payload.get("permite_saldos_decrecientes", True))
    _validar_metodos(permite_lineal, permite_saldos)

    activo = bool(payload.get("activo", True))

    return {
        "codigo": codigo,
        "descripcion": descripcion,
        "activo": activo,
        "vida_util_meses": vida_util_meses,
        "coeficiente_anual": coeficiente_anual,
        "permite_lineal": permite_lineal,
        "permite_saldos_decrecientes": permite_saldos,
    }


def _serializar(registro: ReglaDepreciacionActivoFijo) -> dict:
    return ReglaDepreciacionActivoFijoSerializer(registro).data


class ReglaDepreciacionActivoFijoService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def listar(user: AbstractUser, *, solo_activos: bool = True) -> dict:
        _validar_permiso_ver(user)
        qs = ReglaDepreciacionActivoFijo.objects.all()
        if solo_activos:
            qs = qs.filter(activo=True)
        registros = list(qs.order_by("descripcion", "id"))
        return {
            "message": "Tipos de activo",
            "data": ReglaDepreciacionActivoFijoSerializer(registros, many=True).data,
        }

    @staticmethod
    def obtener_por_id(user: AbstractUser, registro_id: int) -> dict:
        _validar_permiso_ver(user)
        registro = ReglaDepreciacionActivoFijo.objects.filter(pk=registro_id).first()
        if registro is None:
            raise ReglaDepreciacionNoEncontradaError()
        return {
            "message": "Tipo de activo",
            "data": _serializar(registro),
        }

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser,
        payload: dict,
    ) -> ReglaDepreciacionActivoFijo:
        _validar_permiso_adicionar(user)

        for campo in _CAMPOS_REQUERIDOS_CREAR:
            if not _campo_presente(payload, campo):
                raise ReglaDepreciacionDatoRequeridoError(field=campo)

        campos = _payload_a_campos(payload)
        _validar_codigo_unico(campos["codigo"])

        try:
            registro = ReglaDepreciacionActivoFijo.objects.create(**campos)
        except IntegrityError as exc:
            raise ReglaDepreciacionExistenteError() from exc

        invalidar_cache_reglas_depreciacion()
        return registro

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser,
        registro: ReglaDepreciacionActivoFijo,
        payload: dict,
    ) -> ReglaDepreciacionActivoFijo:
        _validar_permiso_modificar(user)

        for campo in _CAMPOS_REQUERIDOS_MODIFICAR:
            if not _campo_presente(payload, campo):
                raise ReglaDepreciacionDatoRequeridoError(field=campo)

        campos = _payload_a_campos(payload)
        _validar_codigo_unico(campos["codigo"], excluir_id=registro.pk)

        for attr, valor in campos.items():
            setattr(registro, attr, valor)

        try:
            registro.save()
        except IntegrityError as exc:
            raise ReglaDepreciacionExistenteError() from exc

        invalidar_cache_reglas_depreciacion()
        return registro

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser,
        registro: ReglaDepreciacionActivoFijo,
    ) -> None:
        _validar_permiso_eliminar(user)
        if ActivoFijoDepreciacion.objects.filter(regla_depreciacion=registro).exists():
            raise ReglaDepreciacionEnUsoError()
        try:
            registro.delete()
        except IntegrityError as exc:
            raise ReglaDepreciacionEnUsoError() from exc
        invalidar_cache_reglas_depreciacion()

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        _validar_permiso_eliminar(user)

        if not ReglaDepreciacionActivoFijo.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = 0
        no_eliminados = 0
        for registro in ReglaDepreciacionActivoFijo.objects.all():
            if ActivoFijoDepreciacion.objects.filter(
                regla_depreciacion=registro
            ).exists():
                no_eliminados += 1
                continue
            try:
                registro.delete()
                eliminados += 1
            except IntegrityError:
                no_eliminados += 1

        invalidar_cache_reglas_depreciacion()
        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = ReglaDepreciacionActivoFijoService.eliminar_todos(user=request.user)
        return {
            "message": "Tipos de activo eliminados exitosamente",
            "data": resultado,
        }
