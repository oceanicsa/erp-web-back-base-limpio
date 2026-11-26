"""Servicio — verificación y organización de saldos contables."""

from __future__ import annotations

import logging
import re
from decimal import Decimal
from typing import Any

from django.contrib.auth import get_user_model
from django.db import connections, transaction
from django.db.models import Q
from django.db.utils import DatabaseError

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.models.periodo import Periodo
from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_verificacion_saldos_contables import (
    SaldoContableDatoRequeridoError,
    SaldoContablePermissionError,
    SaldoContableVerificacionErrorInesperadoError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.models.tmp_saldo_contabilidad_verificacion import (
    TmpSaldoContabilidadVerificacion,
)
from ewoa.core.services.company_db_resolver import get_company_db_name

User = get_user_model()
logger = logging.getLogger(__name__)
_TOLERANCIA = Decimal("0.000001")


def _parse_bool(valor: Any, *, field: str) -> bool:
    if valor is None:
        raise SaldoContableDatoRequeridoError(field=field)
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        if valor in (0, 0.0):
            return False
        if valor in (1, 1.0):
            return True
    texto = str(valor).strip().lower()
    if texto in ("true", "1", "yes", "si", "sí", "on"):
        return True
    if texto in ("false", "0", "no", "off"):
        return False
    raise SaldoContableDatoRequeridoError(field=field)


def _parse_bool_opcional(valor: Any) -> bool:
    if valor is None:
        return False
    return _parse_bool(valor, field="meses_siguientes")


def _saldo_final(
    saldo_anterior: Decimal,
    total_debitos: Decimal,
    total_creditos: Decimal,
) -> Decimal:
    return saldo_anterior + total_debitos - total_creditos


def _format_decimal_moneda(valor: Decimal) -> str:
    return format(valor.quantize(Decimal("0.000001")), "f")


class VerificacionSaldosContablesService:
    @staticmethod
    def _validar_permiso(user) -> None:
        if user is None or not user.is_authenticated:
            raise SaldoContablePermissionError()
        if not user.has_perm("contabilidad.add_tmpsaldocontabilidadverificacion"):
            raise SaldoContablePermissionError()

    @staticmethod
    def _resolver_db_alias(user) -> str:
        empresa = getattr(user, "empresa", None)
        if empresa is None:
            raise SaldoContableVerificacionErrorInesperadoError(
                "Usuario sin empresa asignada."
            )
        db_alias = get_company_db_name(empresa.id)
        if not db_alias or db_alias not in connections:
            raise SaldoContableVerificacionErrorInesperadoError(
                "Base de datos de la empresa no disponible."
            )
        return db_alias

    @staticmethod
    def _validar_cuenta_contable(cuenta_id: int, *, db_alias: str) -> None:
        cuenta = PlanDeCuentas.objects.using(db_alias).filter(pk=cuenta_id).first()
        if cuenta is None:
            raise PlanDeCuentasNoEncontradaError()
        if not cuenta.activo:
            raise PlanDeCuentasInactivaError()
        if cuenta.tipo_cuenta != TipoCuentaChoices.DETALLE:
            raise PlanDeCuentasTipoMovimientoRequeridaError()

    @staticmethod
    def _periodos_a_procesar(
        db_alias: str,
        anio: int,
        mes: int,
        *,
        meses_siguientes: bool,
    ) -> list[tuple[int, int]]:
        if not meses_siguientes:
            return [(anio, mes)]
        filas = (
            Periodo.objects.using(db_alias)
            .filter(Q(anio__gt=anio) | Q(anio=anio, mes__gte=mes))
            .order_by("anio", "mes")
            .values_list("anio", "mes")
        )
        periodos = [(int(a), int(m)) for a, m in filas]
        return periodos or [(anio, mes)]

    @staticmethod
    def _validar_periodos(
        db_alias: str,
        periodos: list[tuple[int, int]],
        *,
        anio: int,
        mes: int,
    ) -> None:
        for anio_p, mes_p in periodos:
            periodo = (
                Periodo.objects.using(db_alias).filter(anio=anio_p, mes=mes_p).first()
            )
            if periodo is None:
                raise PeriodoNotFoundError()
            if not periodo.esta_abierto():
                raise PeriodoClosedError()

    @staticmethod
    def _ejecutar_periodo(
        *,
        db_alias: str,
        user,
        anio: int,
        mes: int,
        cuenta_contable_id: int | None,
        corregir_saldos: bool,
        identificador: str,
    ) -> None:
        modo = "Verificar y organizar" if corregir_saldos else "Verificar"
        cuenta_param = (
            f"{cuenta_contable_id}::BIGINT" if cuenta_contable_id else "NULL::BIGINT"
        )
        with connections[db_alias].cursor() as cursor:
            cursor.execute(
                f"""
                SELECT fn_verificar_organizar_saldos_contables(
                    %s::INTEGER,
                    %s::INTEGER,
                    {cuenta_param},
                    %s::TEXT,
                    %s::TEXT,
                    %s::BIGINT
                )
                """,
                [anio, mes, modo, identificador, user.id],
            )

    @staticmethod
    def _limpiar_tmp_identificador(
        *,
        db_alias: str,
        identificador: str,
        user_id: int,
    ) -> None:
        TmpSaldoContabilidadVerificacion.objects.using(db_alias).filter(
            identificador=identificador,
            usuario_id=user_id,
        ).delete()

    @staticmethod
    def _serializar_resultados(
        *,
        db_alias: str,
        identificador: str,
        user_id: int,
    ) -> list[dict]:
        resultados = (
            TmpSaldoContabilidadVerificacion.objects.using(db_alias)
            .filter(identificador=identificador, usuario_id=user_id)
            .select_related("cuenta_contable", "tercero", "centro_costo")
            .order_by(
                "anio",
                "mes",
                "cuenta_contable__cuenta_contable",
                "tercero_id",
                "centro_costo_id",
            )
        )
        data: list[dict] = []
        for row in resultados:
            saldo_sistema = _saldo_final(
                row.saldo_anterior_sistema,
                row.total_debitos_sistema,
                row.total_creditos_sistema,
            )
            saldo_calculado = _saldo_final(
                row.saldo_anterior_calculado,
                row.total_debitos_calculado,
                row.total_creditos_calculado,
            )
            saldo_ajuste = saldo_calculado - saldo_sistema
            if abs(saldo_ajuste) <= _TOLERANCIA:
                continue
            data.append(
                {
                    "anio": row.anio,
                    "mes": row.mes,
                    "cuenta": row.cuenta_contable_id,
                    "cuenta_cod": row.cuenta_contable.cuenta_contable,
                    "cuenta_desc": row.cuenta_contable.descripcion,
                    "tercero": row.tercero_id,
                    "tercero_desc": row.tercero.descripcion if row.tercero_id else None,
                    "centro_costo": row.centro_costo_id,
                    "centro_costo_desc": (
                        row.centro_costo.descripcion if row.centro_costo_id else None
                    ),
                    "saldo_sistema": _format_decimal_moneda(saldo_sistema),
                    "saldo_calculado": _format_decimal_moneda(saldo_calculado),
                    "saldo_ajuste": _format_decimal_moneda(saldo_ajuste),
                }
            )
        return data

    @classmethod
    def verificar(cls, user, data: dict[str, Any]) -> dict[str, Any]:
        cls._validar_permiso(user)

        if data.get("anio") in (None, ""):
            raise SaldoContableDatoRequeridoError(field="anio")
        if data.get("mes") in (None, ""):
            raise SaldoContableDatoRequeridoError(field="mes")
        corregir_saldos = _parse_bool(
            data.get("corregir_saldos"),
            field="corregir_saldos",
        )
        identificador = data.get("identificador")
        if identificador in (None, ""):
            raise SaldoContableDatoRequeridoError(field="identificador")
        if not isinstance(identificador, str) or not re.match(
            r"^\d{14}$", identificador
        ):
            raise SaldoContableDatoRequeridoError(field="identificador")

        try:
            anio = int(data["anio"])
        except (TypeError, ValueError) as exc:
            raise SaldoContableDatoRequeridoError(field="anio") from exc
        try:
            mes = int(data["mes"])
        except (TypeError, ValueError) as exc:
            raise SaldoContableDatoRequeridoError(field="mes") from exc

        if not (2000 <= anio <= 2999):
            raise SaldoContableDatoRequeridoError(field="anio")
        if not (1 <= mes <= 13):
            raise SaldoContableDatoRequeridoError(field="mes")

        cuenta_contable_id = data.get("cuenta_contable")
        if cuenta_contable_id not in (None, ""):
            try:
                cuenta_contable_id = int(cuenta_contable_id)
            except (TypeError, ValueError) as exc:
                raise SaldoContableDatoRequeridoError(field="cuenta_contable") from exc

        meses_siguientes = _parse_bool_opcional(data.get("meses_siguientes"))
        db_alias = cls._resolver_db_alias(user)

        if cuenta_contable_id is not None:
            cls._validar_cuenta_contable(cuenta_contable_id, db_alias=db_alias)

        periodos = cls._periodos_a_procesar(
            db_alias,
            anio,
            mes,
            meses_siguientes=meses_siguientes,
        )
        cls._validar_periodos(db_alias, periodos, anio=anio, mes=mes)

        try:
            with transaction.atomic(using=db_alias):
                cls._limpiar_tmp_identificador(
                    db_alias=db_alias,
                    identificador=identificador,
                    user_id=user.id,
                )
                with connections[db_alias].cursor() as cursor:
                    cursor.execute(
                        "SELECT fn_limpiar_tmp_saldo_contabilidad_verificacion()"
                    )
                for anio_p, mes_p in periodos:
                    cls._ejecutar_periodo(
                        db_alias=db_alias,
                        user=user,
                        anio=anio_p,
                        mes=mes_p,
                        cuenta_contable_id=cuenta_contable_id,
                        corregir_saldos=corregir_saldos,
                        identificador=identificador,
                    )
        except DatabaseError as exc:
            logger.exception("Error de BD verificando saldos contables")
            raise SaldoContableVerificacionErrorInesperadoError(
                "Error de base de datos al verificar/organizar saldos contables."
            ) from exc

        data = cls._serializar_resultados(
            db_alias=db_alias,
            identificador=identificador,
            user_id=user.id,
        )

        return {
            "message": (
                "Sin saldos desfasados" if not data else "Verificación realizada"
            ),
            "data": data,
        }
