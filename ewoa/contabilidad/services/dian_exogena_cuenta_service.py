"""Servicios — cuentas concepto información exógena DIAN (tenant ERP)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_exogena_concepto import (
    ExogenaConceptoInactivoError,
    ExogenaConceptoNoEncontradoError,
)
from ewoa.contabilidad.errors.errores_exogena_cuenta import (
    ExogenaCuentaColumnaDestinoInvalidaError,
    ExogenaCuentaDatoRequeridoError,
    ExogenaCuentaExistenteError,
    ExogenaCuentaNoEncontradaError,
    ExogenaCuentaPermissionError,
)
from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaConcepto,
    DianExogenaCuentaContable,
    ModoCalculoValorExogenaChoices,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.serializers.dian_exogena_cuenta import (
    DianExogenaCuentaContableSerializer,
)
from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
    DianExogenaColumnaDestinoService,
)

_CAMPOS_REQUERIDOS = ("concepto", "cuenta_contable", "modo_calculo_valor")
_MODOS_VALIDOS = {choice.value for choice in ModoCalculoValorExogenaChoices}


def _campo_presente(payload: dict, campo: str) -> bool:
    if campo not in payload:
        return False
    valor = payload[campo]
    if campo == "modo_calculo_valor":
        if valor in (None, ""):
            return False
        return not (isinstance(valor, str) and not valor.strip())
    return valor not in (None, "")


def _validar_permiso_adicionar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.add_dianexogenacuentacontable"):
        raise ExogenaCuentaPermissionError(action="adicionar")


def _validar_permiso_modificar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.change_dianexogenacuentacontable"
    ):
        raise ExogenaCuentaPermissionError(action="modificar")


def _validar_permiso_eliminar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.delete_dianexogenacuentacontable"
    ):
        raise ExogenaCuentaPermissionError(action="eliminar")


def _validar_permiso_consultar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_dianexogenacuentacontable"):
        raise ExogenaCuentaPermissionError(action="consultar")


def _parse_entero(valor: Any, *, campo: str) -> int:
    if isinstance(valor, bool):
        raise ExogenaCuentaDatoRequeridoError(field=campo)
    try:
        return int(valor)
    except (TypeError, ValueError) as exc:
        raise ExogenaCuentaDatoRequeridoError(field=campo) from exc


def _resolver_concepto(concepto_id: int) -> DianExogenaConcepto:
    try:
        concepto = DianExogenaConcepto.objects.select_related("formato").get(
            pk=concepto_id
        )
    except DianExogenaConcepto.DoesNotExist as exc:
        raise ExogenaConceptoNoEncontradoError() from exc
    if not concepto.activo:
        raise ExogenaConceptoInactivoError()
    return concepto


def _resolver_cuenta_contable(cuenta_id: int) -> PlanDeCuentas:
    try:
        cuenta = PlanDeCuentas.objects.get(pk=cuenta_id)
    except PlanDeCuentas.DoesNotExist as exc:
        raise PlanDeCuentasNoEncontradaError() from exc
    if not cuenta.activo:
        raise PlanDeCuentasInactivaError()
    return cuenta


def _resolver_columna_destino(payload: dict) -> str | None:
    if "columna_destino" not in payload:
        return None
    raw = payload.get("columna_destino")
    if raw in (None, ""):
        return None
    return str(raw).strip().upper()


def _validar_columna_destino(
    concepto: DianExogenaConcepto,
    columna: str | None,
) -> str | None:
    codigo_formato = concepto.formato.formato
    solicita = DianExogenaColumnaDestinoService.formato_solicita_columna_destino(
        codigo_formato
    )
    if not solicita:
        return columna

    if columna is None:
        return None
    if not DianExogenaColumnaDestinoService.columna_valida(codigo_formato, columna):
        raise ExogenaCuentaColumnaDestinoInvalidaError()
    return str(columna).strip().upper()


def _resolver_modo_calculo_valor(payload: dict) -> str:
    raw = payload.get("modo_calculo_valor")
    if raw in (None, ""):
        raise ExogenaCuentaDatoRequeridoError(field="modo_calculo_valor")
    modo = str(raw).strip().upper()
    if not modo:
        raise ExogenaCuentaDatoRequeridoError(field="modo_calculo_valor")
    if modo not in _MODOS_VALIDOS:
        raise ExogenaCuentaDatoRequeridoError(field="modo_calculo_valor")
    return modo


def _validar_unicidad(
    *,
    concepto_id: int,
    cuenta_contable_id: int,
    excluir_id: int | None = None,
) -> None:
    qs = DianExogenaCuentaContable.objects.filter(
        concepto_id=concepto_id,
        cuenta_contable_id=cuenta_contable_id,
    )
    if excluir_id is not None:
        qs = qs.exclude(pk=excluir_id)
    if qs.exists():
        raise ExogenaCuentaExistenteError()


def _cargar_con_relaciones(registro_id: int) -> DianExogenaCuentaContable:
    return DianExogenaCuentaContable.objects.select_related(
        "concepto",
        "cuenta_contable",
    ).get(pk=registro_id)


class DianExogenaCuentaContableService:
    @staticmethod
    def listar(user: AbstractUser) -> dict[str, Any]:
        _validar_permiso_consultar(user)
        registros = DianExogenaCuentaContable.objects.select_related(
            "concepto",
            "cuenta_contable",
        ).order_by("concepto_id", "cuenta_contable_id")
        return {
            "message": "Cuentas Concepto Exógena",
            "data": DianExogenaCuentaContableSerializer(registros, many=True).data,
        }

    @staticmethod
    def obtener_por_id(user: AbstractUser, registro_id: int) -> dict[str, Any]:
        _validar_permiso_consultar(user)
        try:
            registro = DianExogenaCuentaContable.objects.select_related(
                "concepto",
                "cuenta_contable",
            ).get(pk=registro_id)
        except DianExogenaCuentaContable.DoesNotExist as exc:
            raise ExogenaCuentaNoEncontradaError() from exc
        return {
            "message": "Cuenta Concepto Exógena",
            "data": DianExogenaCuentaContableSerializer(registro).data,
        }

    @staticmethod
    @transaction.atomic
    def adicionar(user: AbstractUser, payload: dict) -> DianExogenaCuentaContable:
        _validar_permiso_adicionar(user)

        for campo in _CAMPOS_REQUERIDOS:
            if not _campo_presente(payload, campo):
                raise ExogenaCuentaDatoRequeridoError(field=campo)

        concepto = _resolver_concepto(
            _parse_entero(payload.get("concepto"), campo="concepto")
        )
        cuenta_contable = _resolver_cuenta_contable(
            _parse_entero(payload.get("cuenta_contable"), campo="cuenta_contable")
        )
        columna_destino = _validar_columna_destino(
            concepto,
            _resolver_columna_destino(payload),
        )
        modo_calculo_valor = _resolver_modo_calculo_valor(payload)

        _validar_unicidad(
            concepto_id=concepto.pk,
            cuenta_contable_id=cuenta_contable.pk,
        )

        try:
            registro = DianExogenaCuentaContable.objects.create(
                concepto=concepto,
                cuenta_contable=cuenta_contable,
                columna_destino=columna_destino,
                modo_calculo_valor=modo_calculo_valor,
            )
        except IntegrityError as exc:
            raise ExogenaCuentaExistenteError() from exc

        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    def obtener_o_error(registro_id: int) -> DianExogenaCuentaContable:
        try:
            return _cargar_con_relaciones(registro_id)
        except DianExogenaCuentaContable.DoesNotExist as exc:
            raise ExogenaCuentaNoEncontradaError() from exc

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser,
        registro: DianExogenaCuentaContable,
        *,
        raw_payload: dict,
    ) -> DianExogenaCuentaContable:
        _validar_permiso_modificar(user)

        for campo in _CAMPOS_REQUERIDOS:
            if not _campo_presente(raw_payload, campo):
                raise ExogenaCuentaDatoRequeridoError(field=campo)

        concepto = _resolver_concepto(
            _parse_entero(raw_payload.get("concepto"), campo="concepto")
        )
        cuenta_contable = _resolver_cuenta_contable(
            _parse_entero(raw_payload.get("cuenta_contable"), campo="cuenta_contable")
        )
        modo_calculo_valor = _resolver_modo_calculo_valor(raw_payload)
        if "columna_destino" in raw_payload:
            columna_destino = _validar_columna_destino(
                concepto,
                _resolver_columna_destino(raw_payload),
            )
        else:
            columna_destino = _validar_columna_destino(
                concepto,
                registro.columna_destino,
            )

        _validar_unicidad(
            concepto_id=concepto.pk,
            cuenta_contable_id=cuenta_contable.pk,
            excluir_id=registro.pk,
        )

        registro.concepto = concepto
        registro.cuenta_contable = cuenta_contable
        registro.columna_destino = columna_destino
        registro.modo_calculo_valor = modo_calculo_valor

        try:
            registro.save(
                update_fields=[
                    "concepto",
                    "cuenta_contable",
                    "columna_destino",
                    "modo_calculo_valor",
                ]
            )
        except IntegrityError as exc:
            raise ExogenaCuentaExistenteError() from exc

        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser,
        registro: DianExogenaCuentaContable,
    ) -> None:
        _validar_permiso_eliminar(user)
        registro.delete()

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        _validar_permiso_eliminar(user)

        if not DianExogenaCuentaContable.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = DianExogenaCuentaContable.objects.count()
        DianExogenaCuentaContable.objects.all().delete()
        return {"eliminados": eliminados, "no_eliminados": 0}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = DianExogenaCuentaContableService.eliminar_todos(user=request.user)
        return {
            "message": "Cuentas Concepto exógena eliminadas exitosamente",
            "data": resultado,
        }
