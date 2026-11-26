"""
Servicios de negocio — activos fijos y depreciación por periodo (tenant).

Responsabilidades
-----------------
``ActivoFijoDepreciacionService``
    CRUD de activos (``ctp_activo_fijo_depreciacion``). Valida regla, cuentas,
    vida útil y método. Con periodos guardados solo permite cambiar vida útil
    (recalcula cuotas futuras con meses ya depreciados).

``DepreciacionPeriodoService``
    - ``calcular_preview``: simula cuotas del mes sin persistir.
    - ``proyectar_activo`` / ``proyectar_parametros``: tabla CA-01 vida útil completa.
    - ``guardar_periodo``: crea filas en ``ctp_depreciacion_periodo`` y actualiza
      valor en libros / estado del activo.
    - ``historico_activo``: listado de cuotas por activo.

``ActivoFijoDepreciacionService.progreso_activo``: resumen RN-12.

La contabilización del asiento (Fase 2) está en ``depreciacion_contabilizar_service``.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction
from django.db.models import QuerySet
from django.utils.translation import gettext as _

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto
from ewoa.contabilidad.errors.errores_depreciacion import (
    DepreciacionActivoFinalizadoError,
    DepreciacionConfigVigenteError,
    DepreciacionDatoRequeridoError,
    DepreciacionDatosInvalidosError,
    DepreciacionMesCierreError,
    DepreciacionNoEncontradaError,
    DepreciacionPeriodoCerradoError,
    DepreciacionPeriodoNoExisteError,
    DepreciacionPermissionError,
    DepreciacionSinCompraError,
)
from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.models.depreciacion_periodo import DepreciacionPeriodo
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.services.depreciacion_calculo_service import (
    ParamsCuotaDepreciacion,
    calcular_cuota_mes,
    proyectar_tabla_depreciacion,
)
from ewoa.contabilidad.services.depreciacion_constants import (
    MES_CIERRE_CONTABLE,
    PORCENTAJE_RESIDUAL_MINIMO_SALDOS_DECRECIENTES,
    EstadoActivoFijoDepreciacionChoices,
    EstadoDepreciacionPeriodoChoices,
    MetodoDepreciacionChoices,
)
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.utils.date_utils import safe_parse_date


def _validar_permiso_activo(user: AbstractUser | None, codename: str) -> None:
    if user is None or not user.has_perm(f"contabilidad.{codename}"):
        raise DepreciacionPermissionError()


def _validar_permiso_depreciar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.depreciacionperiodo_generate"):
        raise DepreciacionPermissionError(action="calcular")


def _parse_decimal(valor: Any, campo: str) -> Decimal:
    try:
        return Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise DepreciacionDatosInvalidosError(
            f"El campo {campo} no es válido.", field=campo
        ) from exc


def _validar_periodo(anio: int, mes: int) -> None:
    if mes == MES_CIERRE_CONTABLE:
        raise DepreciacionMesCierreError()
    if not (1 <= mes <= 12):
        raise DepreciacionDatosInvalidosError(
            "El mes debe estar entre 1 y 12.", field="mes"
        )
    if anio < 1900:
        raise DepreciacionDatosInvalidosError(
            _("El año no es válido."),
            field="anio",
        )


def _validar_periodo_contable_abierto(anio: int, mes: int) -> None:
    try:
        periodo_existe_y_esta_abierto(anio, mes)
    except PeriodoNotFoundError as exc:
        raise DepreciacionPeriodoNoExisteError() from exc
    except PeriodoClosedError as exc:
        raise DepreciacionPeriodoCerradoError() from exc


def _validar_fecha_adquisicion_periodo_abierto(fecha_adquisicion: date) -> None:
    _validar_periodo_contable_abierto(fecha_adquisicion.year, fecha_adquisicion.month)


def _resolver_cuenta(cuenta_id: int | None, campo: str) -> PlanDeCuentas:
    if not cuenta_id:
        raise DepreciacionDatoRequeridoError(field=campo)
    try:
        return PlanDeCuentas.objects.get(pk=cuenta_id, activo=True)
    except PlanDeCuentas.DoesNotExist as exc:
        raise DepreciacionNoEncontradaError(entidad="cuenta contable") from exc


def _validar_activo_payload(
    payload: dict,
    *,
    regla: ReglaDepreciacionActivoFijo,
    requiere_cuentas: bool = True,
) -> dict[str, Any]:
    descripcion = str(payload.get("descripcion", "")).strip()
    if not descripcion:
        raise DepreciacionDatoRequeridoError(field="descripcion")

    fecha_raw = payload.get("fecha_adquisicion")
    if not fecha_raw:
        raise DepreciacionDatoRequeridoError(field="fecha_adquisicion")
    try:
        fecha_adquisicion = safe_parse_date(fecha_raw)
    except (TypeError, ValueError) as exc:
        raise DepreciacionDatosInvalidosError(
            "El campo fecha_adquisicion no es válido.",
            field="fecha_adquisicion",
        ) from exc

    valor_inicial = _parse_decimal(payload.get("valor_inicial"), "valor_inicial")
    valor_residual = _parse_decimal(payload.get("valor_residual", 0), "valor_residual")
    if valor_residual >= valor_inicial:
        raise DepreciacionDatosInvalidosError(
            "El valor residual debe ser menor al valor inicial.",
            field="valor_residual",
        )

    vida_util_meses = int(payload.get("vida_util_meses") or 0)
    if vida_util_meses <= 0:
        raise DepreciacionDatosInvalidosError(
            "La vida útil debe ser mayor a cero.", field="vida_util_meses"
        )
    if vida_util_meses > regla.vida_util_meses:
        raise DepreciacionDatosInvalidosError(
            "La vida útil no puede superar la definida en la regla.",
            field="vida_util_meses",
        )

    metodo = int(payload.get("metodo_depreciacion") or 0)
    if metodo == MetodoDepreciacionChoices.LINEA_RECTA and not regla.permite_lineal:
        raise DepreciacionDatosInvalidosError(
            "La regla no permite línea recta.", field="metodo_depreciacion"
        )
    if (
        metodo == MetodoDepreciacionChoices.SALDOS_DECRECIENTES
        and not regla.permite_saldos_decrecientes
    ):
        raise DepreciacionDatosInvalidosError(
            "La regla no permite saldos decrecientes.", field="metodo_depreciacion"
        )
    if metodo not in MetodoDepreciacionChoices.values:
        raise DepreciacionDatosInvalidosError(
            "Método de depreciación no válido.", field="metodo_depreciacion"
        )

    if metodo == MetodoDepreciacionChoices.SALDOS_DECRECIENTES:
        min_residual = (
            valor_inicial
            * PORCENTAJE_RESIDUAL_MINIMO_SALDOS_DECRECIENTES
            / Decimal("100")
        )
        if valor_residual < min_residual:
            raise DepreciacionDatosInvalidosError(
                "En saldos decrecientes el valor residual no puede ser inferior "
                "al 10 % del valor inicial.",
                field="valor_residual",
            )

    cuenta_gasto = None
    cuenta_acumulada = None
    if requiere_cuentas:
        cuenta_gasto = _resolver_cuenta(
            payload.get("cuenta_gasto_id"),
            "cuenta_gasto_id",
        )
        cuenta_acumulada = _resolver_cuenta(
            payload.get("cuenta_acumulada_id"),
            "cuenta_acumulada_id",
        )
    else:
        raw_gasto = payload.get("cuenta_gasto_id")
        raw_acumulada = payload.get("cuenta_acumulada_id")
        if raw_gasto not in (None, ""):
            cuenta_gasto = _resolver_cuenta(raw_gasto, "cuenta_gasto_id")
        if raw_acumulada not in (None, ""):
            cuenta_acumulada = _resolver_cuenta(raw_acumulada, "cuenta_acumulada_id")

    return {
        "descripcion": descripcion,
        "fecha_adquisicion": fecha_adquisicion,
        "valor_inicial": valor_inicial,
        "valor_residual": valor_residual,
        "vida_util_meses": vida_util_meses,
        "metodo_depreciacion": metodo,
        "cuenta_gasto": cuenta_gasto,
        "cuenta_acumulada": cuenta_acumulada,
        "valor_libros": valor_inicial,
        "meses_depreciados": 0,
        "estado": EstadoActivoFijoDepreciacionChoices.ACTIVO,
    }


def _resolver_maestro_activo_fijo(payload: dict) -> Any:
    """Resuelve el maestro ``ActivoFijo`` (obligatorio) y enriquece el payload."""
    from ewoa.contabilidad.models.activo_fijo import ActivoFijo
    from ewoa.contabilidad.services.activo_fijo_service import ActivoFijoService

    raw = payload.get("activo_fijo_id")
    if raw in (None, ""):
        raise DepreciacionDatoRequeridoError(field="activo_fijo_id")
    try:
        maestro = ActivoFijo.objects.select_related("regla_depreciacion").get(
            pk=int(raw), activo=True
        )
    except (ActivoFijo.DoesNotExist, TypeError, ValueError) as exc:
        raise DepreciacionDatosInvalidosError(
            "El activo fijo no existe o no está activo.",
            field="activo_fijo_id",
        ) from exc

    if ActivoFijoDepreciacion.objects.filter(
        activo_fijo_id=maestro.id,
        estado=EstadoActivoFijoDepreciacionChoices.ACTIVO,
    ).exists():
        raise DepreciacionConfigVigenteError()

    if ActivoFijoDepreciacion.objects.filter(activo_fijo_id=maestro.id).exists():
        raise DepreciacionDatosInvalidosError(
            "Este activo fijo ya tiene una configuración de depreciación registrada.",
            field="activo_fijo_id",
        )

    if not ActivoFijoService.tiene_movimientos_compra(maestro):
        raise DepreciacionSinCompraError()

    # Enriquecer payload con datos del maestro / compra si faltan.
    if not str(payload.get("descripcion", "")).strip():
        payload["descripcion"] = maestro.descripcion
    if not payload.get("regla_depreciacion_id"):
        payload["regla_depreciacion_id"] = maestro.regla_depreciacion_id
    if payload.get("valor_inicial") in (None, ""):
        sugerido = ActivoFijoService.valor_adquisicion_compra(maestro)
        if sugerido is not None:
            payload["valor_inicial"] = sugerido
    if not payload.get("fecha_adquisicion"):
        from ewoa.contabilidad.services.activo_fijo_documento_service import (
            ActivoFijoDocumentoService,
        )

        linea = (
            ActivoFijoDocumentoService.queryset_compras_vigentes()
            .filter(activo_fijo_id=maestro.id)
            .select_related("documento")
            .order_by("id")
            .first()
        )
        if linea is not None:
            payload["fecha_adquisicion"] = linea.documento.fecha
    if payload.get("vida_util_meses") in (None, ""):
        if maestro.vida_util:
            payload["vida_util_meses"] = maestro.vida_util
    return maestro


def _linea_depreciacion(activo: ActivoFijoDepreciacion) -> dict[str, Any]:
    regla = activo.regla_depreciacion
    cuota = calcular_cuota_mes(ParamsCuotaDepreciacion.from_activo(activo))
    valor_final = activo.valor_libros - cuota
    return {
        "activo_fijo_id": activo.id,
        "descripcion": activo.descripcion,
        "regla_codigo": regla.codigo,
        "metodo_depreciacion": activo.metodo_depreciacion,
        "valor_libros_inicial": str(activo.valor_libros),
        "cuota_depreciacion": str(cuota),
        "valor_libros_final": str(valor_final),
        "meses_depreciados": activo.meses_depreciados,
        "estado_activo": activo.estado,
    }


def _asiento_sugerido_por_regla(
    regla_depreciacion_id: int,
) -> dict[str, Any] | None:
    from ewoa.contabilidad.services.parametrizacion_asiento_depreciacion_service import (
        ParametrizacionAsientoDepreciacionService,
    )

    param = ParametrizacionAsientoDepreciacionService.resolver_para_activo(
        regla_depreciacion_id=regla_depreciacion_id
    )
    if param is None or not param.lineas.exists():
        return None
    return {
        "origen": "parametrizacion",
        "parametrizacion_id": param.id,
        "lineas": [
            {
                "orden": linea.orden,
                "cuenta_contable_id": linea.cuenta_contable_id,
                "cuenta_contable_cod": linea.cuenta_contable.cuenta_contable,
                "naturaleza": linea.naturaleza,
                "tipo_valor": linea.tipo_valor,
                "porcentaje": (
                    str(linea.porcentaje) if linea.porcentaje is not None else None
                ),
            }
            for linea in param.lineas.all().order_by("orden", "id")
        ],
    }


def _asiento_sugerido_por_regla_y_cuentas(
    *,
    regla_depreciacion_id: int,
    cuenta_gasto,
    cuenta_acumulada,
) -> dict[str, Any]:
    param_asiento = _asiento_sugerido_por_regla(regla_depreciacion_id)
    if param_asiento is not None:
        return param_asiento
    return {
        "origen": "activo",
        "cuenta_gasto_id": cuenta_gasto.id,
        "cuenta_gasto_cod": cuenta_gasto.cuenta_contable,
        "naturaleza_gasto": "D",
        "cuenta_acumulada_id": cuenta_acumulada.id,
        "cuenta_acumulada_cod": cuenta_acumulada.cuenta_contable,
        "naturaleza_acumulada": "C",
    }


def _asiento_sugerido_simulacion(
    *,
    regla_depreciacion_id: int,
    cuenta_gasto,
    cuenta_acumulada,
) -> dict[str, Any]:
    """Asiento sugerido para simulación; cuentas opcionales."""
    param_asiento = _asiento_sugerido_por_regla(regla_depreciacion_id)
    if param_asiento is not None:
        return param_asiento
    return {
        "origen": "activo",
        "cuenta_gasto_id": cuenta_gasto.id if cuenta_gasto is not None else None,
        "cuenta_gasto_cod": (
            cuenta_gasto.cuenta_contable if cuenta_gasto is not None else ""
        ),
        "naturaleza_gasto": "D",
        "cuenta_acumulada_id": (
            cuenta_acumulada.id if cuenta_acumulada is not None else None
        ),
        "cuenta_acumulada_cod": (
            cuenta_acumulada.cuenta_contable if cuenta_acumulada is not None else ""
        ),
        "naturaleza_acumulada": "C",
    }


def _asiento_sugerido(activo: ActivoFijoDepreciacion) -> dict[str, Any]:
    return _asiento_sugerido_por_regla_y_cuentas(
        regla_depreciacion_id=activo.regla_depreciacion_id,
        cuenta_gasto=activo.cuenta_gasto,
        cuenta_acumulada=activo.cuenta_acumulada,
    )


def _mapa_periodos_guardados(activo_id: int) -> dict[tuple[int, int], int]:
    return {
        (p.anio, p.mes): p.estado
        for p in DepreciacionPeriodo.objects.filter(activo_fijo_id=activo_id).only(
            "anio", "mes", "estado"
        )
    }


class ActivoFijoDepreciacionService:
    """Alta, modificación y baja de activos fijos de la empresa."""

    @staticmethod
    def queryset_listado() -> QuerySet[ActivoFijoDepreciacion]:
        return ActivoFijoDepreciacion.objects.select_related(
            "regla_depreciacion",
            "activo_fijo",
            "cuenta_gasto",
            "cuenta_acumulada",
            "creado_por",
        ).order_by("descripcion", "id")

    @staticmethod
    @transaction.atomic
    def crear(user: AbstractUser, payload: dict) -> ActivoFijoDepreciacion:
        _validar_permiso_activo(user, "add_activofijodepreciacion")
        payload = {**payload}
        maestro = _resolver_maestro_activo_fijo(payload)

        regla_id = payload.get("regla_depreciacion_id")
        if not regla_id:
            raise DepreciacionDatoRequeridoError(field="regla_depreciacion_id")
        try:
            regla = ReglaDepreciacionActivoFijo.objects.get(pk=regla_id, activo=True)
        except ReglaDepreciacionActivoFijo.DoesNotExist as exc:
            raise DepreciacionNoEncontradaError(
                entidad="regla de depreciación"
            ) from exc

        campos = _validar_activo_payload(payload, regla=regla)
        _validar_fecha_adquisicion_periodo_abierto(campos["fecha_adquisicion"])
        return ActivoFijoDepreciacion.objects.create(
            regla_depreciacion=regla,
            activo_fijo=maestro,
            creado_por=user,
            **campos,
        )

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser,
        activo: ActivoFijoDepreciacion,
        payload: dict,
    ) -> ActivoFijoDepreciacion:
        _validar_permiso_activo(user, "change_activofijodepreciacion")
        if activo.estado == EstadoActivoFijoDepreciacionChoices.FINALIZADO:
            raise DepreciacionActivoFinalizadoError()

        # Con periodos ya guardados: solo vida útil (recalcula cuotas futuras).
        if activo.periodos.exists():
            if "vida_util_meses" not in payload or payload["vida_util_meses"] in (
                None,
                "",
            ):
                raise DepreciacionDatosInvalidosError(
                    "Con depreciaciones guardadas solo se puede modificar la vida útil.",
                    field="vida_util_meses",
                )

            valores_actuales = {
                "regla_depreciacion_id": activo.regla_depreciacion_id,
                "activo_fijo_id": activo.activo_fijo_id,
                "descripcion": activo.descripcion,
                "fecha_adquisicion": (
                    activo.fecha_adquisicion.isoformat()
                    if activo.fecha_adquisicion
                    else None
                ),
                "valor_inicial": str(activo.valor_inicial),
                "valor_residual": str(activo.valor_residual),
                "metodo_depreciacion": activo.metodo_depreciacion,
                "cuenta_gasto_id": activo.cuenta_gasto_id,
                "cuenta_acumulada_id": activo.cuenta_acumulada_id,
            }
            for campo, actual in valores_actuales.items():
                if campo not in payload or payload[campo] in (None, ""):
                    continue
                if str(payload[campo]) != str(actual):
                    raise DepreciacionDatosInvalidosError(
                        "Con depreciaciones guardadas solo se puede modificar "
                        "la vida útil.",
                        field=campo,
                    )

            nueva_vida = int(payload["vida_util_meses"])
            if nueva_vida <= 0:
                raise DepreciacionDatosInvalidosError(
                    "La vida útil debe ser mayor a cero.", field="vida_util_meses"
                )
            if nueva_vida <= activo.meses_depreciados:
                raise DepreciacionDatosInvalidosError(
                    "La vida útil debe ser mayor a los meses ya depreciados.",
                    field="vida_util_meses",
                )
            if nueva_vida > activo.regla_depreciacion.vida_util_meses:
                raise DepreciacionDatosInvalidosError(
                    "La vida útil no puede superar la definida en la regla.",
                    field="vida_util_meses",
                )
            activo.vida_util_meses = nueva_vida
            if activo.meses_depreciados < nueva_vida:
                activo.estado = EstadoActivoFijoDepreciacionChoices.ACTIVO
            activo.save(update_fields=["vida_util_meses", "estado", "updated_at"])
            return activo

        regla_id = payload.get("regla_depreciacion_id", activo.regla_depreciacion_id)
        try:
            regla = ReglaDepreciacionActivoFijo.objects.get(pk=regla_id, activo=True)
        except ReglaDepreciacionActivoFijo.DoesNotExist as exc:
            raise DepreciacionNoEncontradaError(
                entidad="regla de depreciación"
            ) from exc

        campos = _validar_activo_payload(payload, regla=regla)
        if "fecha_adquisicion" in campos:
            _validar_fecha_adquisicion_periodo_abierto(campos["fecha_adquisicion"])
        for attr, valor in campos.items():
            setattr(activo, attr, valor)
        activo.regla_depreciacion = regla
        activo.save()
        return activo

    @staticmethod
    @transaction.atomic
    def eliminar(user: AbstractUser, activo: ActivoFijoDepreciacion) -> None:
        _validar_permiso_activo(user, "delete_activofijodepreciacion")
        if activo.periodos.filter(
            estado=EstadoDepreciacionPeriodoChoices.CONTABILIZADO
        ).exists():
            raise DepreciacionDatosInvalidosError(
                "No se puede eliminar un activo con depreciaciones contabilizadas.",
                field="id",
            )
        activo.delete()

    @staticmethod
    def progreso_activo(activo_id: int) -> dict[str, Any]:
        """Resumen RN-12: cuotas, porcentaje depreciado y valor en libros."""
        try:
            activo = ActivoFijoDepreciacion.objects.select_related(
                "cuenta_gasto", "cuenta_acumulada", "regla_depreciacion"
            ).get(pk=activo_id)
        except ActivoFijoDepreciacion.DoesNotExist as exc:
            raise DepreciacionNoEncontradaError(entidad="activo fijo") from exc

        base_depreciable = activo.valor_inicial - activo.valor_residual
        depreciado = activo.valor_inicial - activo.valor_libros
        if base_depreciable > 0:
            porcentaje = (depreciado / base_depreciable) * Decimal("100")
        else:
            porcentaje = Decimal("0")

        cuotas_generadas = activo.meses_depreciados
        cuotas_pendientes = max(0, activo.vida_util_meses - activo.meses_depreciados)

        return {
            "activo_fijo_id": activo.id,
            "descripcion": activo.descripcion,
            "estado": activo.estado,
            "valor_inicial": str(activo.valor_inicial),
            "valor_residual": str(activo.valor_residual),
            "valor_libros_actual": str(activo.valor_libros),
            "vida_util_meses": activo.vida_util_meses,
            "cuotas_generadas": cuotas_generadas,
            "cuotas_pendientes": cuotas_pendientes,
            "porcentaje_depreciado": str(porcentaje.quantize(Decimal("0.0001"))),
            "metodo_depreciacion": activo.metodo_depreciacion,
            "asiento_sugerido": _asiento_sugerido(activo),
        }


class DepreciacionPeriodoService:
    """Cálculo, persistencia e histórico de cuotas mensuales."""

    @staticmethod
    def calcular_preview(
        user: AbstractUser,
        *,
        anio: int,
        mes: int,
        activo_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        _validar_permiso_depreciar(user)
        _validar_periodo(anio, mes)

        qs = ActivoFijoDepreciacion.objects.select_related("regla_depreciacion").filter(
            estado=EstadoActivoFijoDepreciacionChoices.ACTIVO
        )
        if activo_ids is not None:
            qs = qs.filter(pk__in=activo_ids)

        activos = list(qs)
        existente_ids = set(
            DepreciacionPeriodo.objects.filter(
                anio=anio,
                mes=mes,
                activo_fijo_id__in=[a.pk for a in activos],
            ).values_list("activo_fijo_id", flat=True)
        )

        lineas = []
        total_cuota = Decimal("0")
        for activo in activos:
            if activo.pk in existente_ids:
                continue
            linea = _linea_depreciacion(activo)
            total_cuota += Decimal(linea["cuota_depreciacion"])
            lineas.append(linea)

        return {
            "anio": anio,
            "mes": mes,
            "lineas": lineas,
            "total_cuota_depreciacion": str(total_cuota),
            "cantidad_activos": len(lineas),
        }

    @staticmethod
    @atomic_tenant
    def guardar_periodo(
        user: AbstractUser,
        *,
        anio: int,
        mes: int,
        activo_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        _validar_permiso_depreciar(user)
        _validar_periodo(anio, mes)
        _validar_periodo_contable_abierto(anio, mes)

        preview = DepreciacionPeriodoService.calcular_preview(
            user, anio=anio, mes=mes, activo_ids=activo_ids
        )
        if not preview["lineas"]:
            raise DepreciacionDatosInvalidosError(
                "No hay activos pendientes de depreciar en el periodo.",
                field="periodo",
            )

        guardados = []
        for linea in preview["lineas"]:
            activo = ActivoFijoDepreciacion.objects.select_for_update().get(
                pk=linea["activo_fijo_id"]
            )
            if DepreciacionPeriodo.objects.filter(
                activo_fijo=activo, anio=anio, mes=mes
            ).exists():
                continue

            cuota = Decimal(linea["cuota_depreciacion"])
            if cuota <= 0:
                continue

            valor_inicial = activo.valor_libros
            valor_final = valor_inicial - cuota
            periodo = DepreciacionPeriodo.objects.create(
                activo_fijo=activo,
                anio=anio,
                mes=mes,
                cuota_depreciacion=cuota,
                valor_libros_inicial=valor_inicial,
                valor_libros_final=valor_final,
                metodo_depreciacion=activo.metodo_depreciacion,
                calculado_por=user,
            )

            activo.valor_libros = valor_final
            activo.meses_depreciados += 1
            if (
                activo.valor_libros <= activo.valor_residual
                or activo.meses_depreciados >= activo.vida_util_meses
            ):
                activo.valor_libros = max(activo.valor_residual, activo.valor_libros)
                activo.estado = EstadoActivoFijoDepreciacionChoices.FINALIZADO
            activo.save(
                update_fields=[
                    "valor_libros",
                    "meses_depreciados",
                    "estado",
                    "updated_at",
                ]
            )
            guardados.append(periodo.id)

        if not guardados:
            raise DepreciacionDatosInvalidosError(
                "No hay activos pendientes de depreciar en el periodo.",
                field="periodo",
            )

        return {
            "anio": anio,
            "mes": mes,
            "periodos_guardados": guardados,
            "cantidad": len(guardados),
        }

    @staticmethod
    def historico_activo(activo_id: int) -> list[dict[str, Any]]:
        """Cuotas guardadas/contabilizadas de un activo, más recientes primero."""
        periodos = (
            DepreciacionPeriodo.objects.filter(activo_fijo_id=activo_id)
            .select_related("calculado_por", "documento_ct")
            .order_by("-anio", "-mes")
        )
        return [
            {
                "id": p.id,
                "anio": p.anio,
                "mes": p.mes,
                "cuota_depreciacion": str(p.cuota_depreciacion),
                "valor_libros_inicial": str(p.valor_libros_inicial),
                "valor_libros_final": str(p.valor_libros_final),
                "estado": p.estado,
                "documento_ct_id": p.documento_ct_id,
                "fecha_calculo": p.fecha_calculo.isoformat(),
            }
            for p in periodos
        ]

    @staticmethod
    def proyectar_activo(user: AbstractUser, activo_id: int) -> dict[str, Any]:
        """Proyección completa de vida útil para un activo existente (CA-01)."""
        _validar_permiso_depreciar(user)
        try:
            activo = ActivoFijoDepreciacion.objects.select_related(
                "regla_depreciacion", "cuenta_gasto", "cuenta_acumulada"
            ).get(pk=activo_id)
        except ActivoFijoDepreciacion.DoesNotExist as exc:
            raise DepreciacionNoEncontradaError(entidad="activo fijo") from exc

        lineas = proyectar_tabla_depreciacion(
            valor_inicial=activo.valor_inicial,
            valor_residual=activo.valor_residual,
            vida_util_meses=activo.vida_util_meses,
            metodo=activo.metodo_depreciacion,
            fecha_adquisicion=activo.fecha_adquisicion,
            periodos_guardados=_mapa_periodos_guardados(activo.id),
        )
        return {
            "activo_fijo_id": activo.id,
            "descripcion": activo.descripcion,
            "metodo_depreciacion": activo.metodo_depreciacion,
            "fecha_adquisicion": activo.fecha_adquisicion.isoformat(),
            "lineas": lineas,
            "total_periodos": len(lineas),
            "asiento_sugerido": _asiento_sugerido(activo),
        }

    @staticmethod
    def proyectar_parametros(
        user: AbstractUser,
        payload: dict,
    ) -> dict[str, Any]:
        """Simula proyección sin persistir activo (formulario de alta)."""
        _validar_permiso_depreciar(user)
        regla_id = payload.get("regla_depreciacion_id")
        if not regla_id:
            raise DepreciacionDatoRequeridoError(field="regla_depreciacion_id")
        try:
            regla = ReglaDepreciacionActivoFijo.objects.get(pk=regla_id, activo=True)
        except ReglaDepreciacionActivoFijo.DoesNotExist as exc:
            raise DepreciacionNoEncontradaError(
                entidad="regla de depreciación"
            ) from exc

        campos = _validar_activo_payload(payload, regla=regla, requiere_cuentas=False)
        lineas = proyectar_tabla_depreciacion(
            valor_inicial=campos["valor_inicial"],
            valor_residual=campos["valor_residual"],
            vida_util_meses=campos["vida_util_meses"],
            metodo=campos["metodo_depreciacion"],
            fecha_adquisicion=campos["fecha_adquisicion"],
        )
        metodo_sugerido = (
            MetodoDepreciacionChoices.LINEA_RECTA
            if regla.permite_lineal
            else MetodoDepreciacionChoices.SALDOS_DECRECIENTES
        )
        cuenta_gasto = campos["cuenta_gasto"]
        cuenta_acumulada = campos["cuenta_acumulada"]
        return {
            "regla_depreciacion_id": regla.id,
            "regla_codigo": regla.codigo,
            "vida_util_meses_sugerida": regla.vida_util_meses,
            "coeficiente_anual": str(regla.coeficiente_anual),
            "metodo_sugerido": metodo_sugerido,
            "permite_lineal": regla.permite_lineal,
            "permite_saldos_decrecientes": regla.permite_saldos_decrecientes,
            "cuenta_gasto_id": cuenta_gasto.id if cuenta_gasto is not None else None,
            "cuenta_acumulada_id": (
                cuenta_acumulada.id if cuenta_acumulada is not None else None
            ),
            "lineas": lineas,
            "total_periodos": len(lineas),
            "asiento_sugerido": _asiento_sugerido_simulacion(
                regla_depreciacion_id=regla.id,
                cuenta_gasto=cuenta_gasto,
                cuenta_acumulada=cuenta_acumulada,
            ),
        }
