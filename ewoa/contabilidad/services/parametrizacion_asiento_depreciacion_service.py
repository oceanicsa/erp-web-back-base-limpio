"""Servicios — parametrización asiento depreciación (plantilla reutilizable)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_parametrizacion_asiento_depreciacion import (
    ParamAsientoDepAsientoDescuadradoError,
    ParamAsientoDepDatoRequeridoError,
    ParamAsientoDepDatosInvalidosError,
    ParamAsientoDepExistenteError,
    ParamAsientoDepNoEncontradaError,
    ParamAsientoDepPermissionError,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.parametrizacion_asiento_depreciacion import (
    ParametrizacionAsientoDepreciacion,
    ParametrizacionAsientoDepreciacionLinea,
    TipoValorAsientoDepreciacionChoices,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.serializers.parametrizacion_asiento_depreciacion import (
    ParametrizacionAsientoDepreciacionSerializer,
)

_CUOTA_REF = Decimal("100")


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise ParamAsientoDepDatoRequeridoError(field=campo)


def _parse_decimal(valor: Any, field: str) -> Decimal:
    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ParamAsientoDepDatosInvalidosError(
            f"El campo {field} no es un número válido.",
            field=field,
        ) from exc


def _obtener_cuenta(cuenta_id: Any) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise ParamAsientoDepDatoRequeridoError(field="cuenta_contable")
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


def _obtener_tipo_opcional(tipo_id: Any) -> ReglaDepreciacionActivoFijo | None:
    if tipo_id in (None, ""):
        return None
    try:
        pk = int(tipo_id)
    except (TypeError, ValueError) as exc:
        raise ParamAsientoDepDatosInvalidosError(
            "El tipo de activo fijo no es válido.",
            field="tipo_activo_fijo",
        ) from exc
    tipo = ReglaDepreciacionActivoFijo.objects.filter(pk=pk).first()
    if tipo is None:
        raise ParamAsientoDepDatosInvalidosError(
            "El tipo de activo fijo no existe.",
            field="tipo_activo_fijo",
        )
    if not tipo.activo:
        raise ParamAsientoDepDatosInvalidosError(
            "El tipo de activo fijo no está activo.",
            field="tipo_activo_fijo",
        )
    return tipo


def _validar_unicidad(
    tipo: ReglaDepreciacionActivoFijo | None,
    *,
    exclude_id: int | None = None,
    activo: bool = True,
) -> None:
    if not activo:
        return
    qs = ParametrizacionAsientoDepreciacion.objects.filter(activo=True)
    if tipo is None:
        qs = qs.filter(tipo_activo_fijo__isnull=True)
    else:
        qs = qs.filter(tipo_activo_fijo_id=tipo.id)
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    if qs.exists():
        raise ParamAsientoDepExistenteError()


def _parse_lineas(lineas_raw: Any) -> list[dict[str, Any]]:
    if not isinstance(lineas_raw, list) or not lineas_raw:
        raise ParamAsientoDepDatoRequeridoError(field="lineas")

    parseadas: list[dict[str, Any]] = []
    total_debito = Decimal("0")
    total_credito = Decimal("0")

    for idx, raw in enumerate(lineas_raw, start=1):
        if not isinstance(raw, dict):
            raise ParamAsientoDepDatosInvalidosError(
                f"La línea {idx} no es válida.",
                field="lineas",
            )
        cuenta = _obtener_cuenta(
            raw.get("cuenta_contable_id", raw.get("cuenta_contable"))
        )
        naturaleza = str(raw.get("naturaleza") or "").strip().upper()
        if naturaleza not in DebitoCreditoChoices.values:
            raise ParamAsientoDepDatosInvalidosError(
                f"La naturaleza de la línea {idx} debe ser D o C.",
                field="naturaleza",
            )
        tipo_valor = (
            str(raw.get("tipo_valor") or TipoValorAsientoDepreciacionChoices.CUOTA)
            .strip()
            .upper()
        )
        if tipo_valor not in TipoValorAsientoDepreciacionChoices.values:
            raise ParamAsientoDepDatosInvalidosError(
                f"El tipo de valor de la línea {idx} no es válido.",
                field="tipo_valor",
            )
        porcentaje = None
        if tipo_valor == TipoValorAsientoDepreciacionChoices.PORCENTAJE:
            if raw.get("porcentaje") in (None, ""):
                raise ParamAsientoDepDatoRequeridoError(field="porcentaje")
            porcentaje = _parse_decimal(raw.get("porcentaje"), "porcentaje")
            if porcentaje <= 0 or porcentaje > 100:
                raise ParamAsientoDepDatosInvalidosError(
                    "El porcentaje debe estar entre 0 (excl.) y 100.",
                    field="porcentaje",
                )
        orden = int(raw.get("orden") or idx)
        linea_tmp = ParametrizacionAsientoDepreciacionLinea(
            tipo_valor=tipo_valor,
            porcentaje=porcentaje,
        )
        valor = linea_tmp.calcular_valor(_CUOTA_REF)
        if naturaleza == DebitoCreditoChoices.DEBITO:
            total_debito += valor
        else:
            total_credito += valor
        parseadas.append(
            {
                "orden": orden,
                "cuenta_contable": cuenta,
                "naturaleza": naturaleza,
                "tipo_valor": tipo_valor,
                "porcentaje": porcentaje,
            }
        )

    if total_debito != total_credito:
        raise ParamAsientoDepAsientoDescuadradoError()
    if total_debito <= 0:
        raise ParamAsientoDepDatosInvalidosError(
            "El asiento debe tener al menos un débito y un crédito con valor.",
            field="lineas",
        )
    return parseadas


def _cargar(registro_id: int) -> ParametrizacionAsientoDepreciacion:
    registro = (
        ParametrizacionAsientoDepreciacion.objects.select_related("tipo_activo_fijo")
        .prefetch_related("lineas__cuenta_contable")
        .filter(pk=registro_id)
        .first()
    )
    if registro is None:
        raise ParamAsientoDepNoEncontradaError()
    return registro


class ParametrizacionAsientoDepreciacionService:
    """CRUD de plantillas de asiento de depreciación."""

    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        if user is None or not user.has_perm(
            "contabilidad.view_parametrizacionasientodepreciacion"
        ):
            raise ParamAsientoDepPermissionError(action="consultar")

    @staticmethod
    def queryset_listado():
        return ParametrizacionAsientoDepreciacion.objects.select_related(
            "tipo_activo_fijo"
        ).prefetch_related("lineas__cuenta_contable")

    @staticmethod
    def listar(user: AbstractUser) -> dict[str, Any]:
        ParametrizacionAsientoDepreciacionService.validar_permiso_ver(user)
        qs = ParametrizacionAsientoDepreciacionService.queryset_listado().order_by(
            "nombre", "id"
        )
        return {
            "message": "Parametrizaciones de asiento de depreciación",
            "data": ParametrizacionAsientoDepreciacionSerializer(qs, many=True).data,
        }

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> dict[str, Any]:
        ParametrizacionAsientoDepreciacionService.validar_permiso_ver(user)
        registro = _cargar(registro_id)
        return {
            "message": "Parametrización de asiento de depreciación",
            "data": ParametrizacionAsientoDepreciacionSerializer(registro).data,
        }

    @staticmethod
    def resolver_para_activo(
        *,
        regla_depreciacion_id: int | None,
    ) -> ParametrizacionAsientoDepreciacion | None:
        """Prioridad: por tipo activo → global activa."""
        if regla_depreciacion_id:
            por_tipo = (
                ParametrizacionAsientoDepreciacion.objects.filter(
                    activo=True,
                    tipo_activo_fijo_id=regla_depreciacion_id,
                )
                .prefetch_related("lineas__cuenta_contable")
                .order_by("id")
                .first()
            )
            if por_tipo is not None:
                return por_tipo
        return (
            ParametrizacionAsientoDepreciacion.objects.filter(
                activo=True,
                tipo_activo_fijo__isnull=True,
            )
            .prefetch_related("lineas__cuenta_contable")
            .order_by("id")
            .first()
        )

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None, payload: dict
    ) -> ParametrizacionAsientoDepreciacion:
        if user is None or not user.has_perm(
            "contabilidad.add_parametrizacionasientodepreciacion"
        ):
            raise ParamAsientoDepPermissionError()
        _campo_requerido(payload, "nombre")
        _campo_requerido(payload, "lineas")
        nombre = str(payload["nombre"]).strip()
        if not nombre:
            raise ParamAsientoDepDatoRequeridoError(field="nombre")
        if len(nombre) > 120:
            raise ParamAsientoDepDatosInvalidosError(
                "El nombre no puede superar 120 caracteres.",
                field="nombre",
            )
        tipo = _obtener_tipo_opcional(
            payload.get("tipo_activo_fijo_id", payload.get("tipo_activo_fijo"))
        )
        activo = bool(payload.get("activo", True))
        lineas = _parse_lineas(payload["lineas"])
        _validar_unicidad(tipo, activo=activo)

        try:
            registro = ParametrizacionAsientoDepreciacion.objects.create(
                nombre=nombre,
                tipo_activo_fijo=tipo,
                activo=activo,
            )
        except IntegrityError as exc:
            raise ParamAsientoDepExistenteError() from exc

        ParametrizacionAsientoDepreciacionLinea.objects.bulk_create(
            [
                ParametrizacionAsientoDepreciacionLinea(
                    parametrizacion=registro,
                    orden=linea["orden"],
                    cuenta_contable=linea["cuenta_contable"],
                    naturaleza=linea["naturaleza"],
                    tipo_valor=linea["tipo_valor"],
                    porcentaje=linea["porcentaje"],
                )
                for linea in lineas
            ]
        )
        return _cargar(registro.pk)

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> ParametrizacionAsientoDepreciacion:
        if user is None or not user.has_perm(
            "contabilidad.change_parametrizacionasientodepreciacion"
        ):
            raise ParamAsientoDepPermissionError(action="modificar")
        registro = _cargar(registro_id)
        _campo_requerido(payload, "nombre")
        _campo_requerido(payload, "lineas")
        nombre = str(payload["nombre"]).strip()
        if not nombre:
            raise ParamAsientoDepDatoRequeridoError(field="nombre")
        tipo = _obtener_tipo_opcional(
            payload.get(
                "tipo_activo_fijo_id",
                payload.get("tipo_activo_fijo", registro.tipo_activo_fijo_id),
            )
        )
        activo = bool(payload["activo"]) if "activo" in payload else registro.activo
        lineas = _parse_lineas(payload["lineas"])
        _validar_unicidad(tipo, exclude_id=registro.pk, activo=activo)

        registro.nombre = nombre
        registro.tipo_activo_fijo = tipo
        registro.activo = activo
        try:
            registro.save()
        except IntegrityError as exc:
            raise ParamAsientoDepExistenteError() from exc

        registro.lineas.all().delete()
        ParametrizacionAsientoDepreciacionLinea.objects.bulk_create(
            [
                ParametrizacionAsientoDepreciacionLinea(
                    parametrizacion=registro,
                    orden=linea["orden"],
                    cuenta_contable=linea["cuenta_contable"],
                    naturaleza=linea["naturaleza"],
                    tipo_valor=linea["tipo_valor"],
                    porcentaje=linea["porcentaje"],
                )
                for linea in lineas
            ]
        )
        return _cargar(registro.pk)

    @staticmethod
    @transaction.atomic
    def eliminar(user: AbstractUser | None, registro_id: int) -> None:
        if user is None or not user.has_perm(
            "contabilidad.delete_parametrizacionasientodepreciacion"
        ):
            raise ParamAsientoDepPermissionError(action="eliminar")
        registro = _cargar(registro_id)
        registro.delete()
