"""
Servicio — dashboard Indicadores contables (HU-IND-001).

Agrega ``cte_saldo_contable`` por prefijos PUC del período, **solo cuentas
detalle**. No lanza informes pesados (PDF/árbol). Cachea bloques
``CACHE_TTL_INDICADORES`` segundos con clave scoped al alias de BD tenant.

Convenciones:
- PyG / flujo / impuestos de período → movimientos del mes (debitos/creditos),
  sin ``saldo_anterior`` (evita mezclar YTD).
- Balance / cartera / bancos / CxP → saldo final
  ``saldo_anterior + debitos − creditos`` (mismo criterio que informes de saldos).
- Flujo de caja fase 1 = movimientos brutos grupo 11 (no estado de flujos).
- Cartera / CxP fase 1 = solo PUC (13 / 22), no módulos CxC/CxP.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Sequence

from django.contrib.auth.models import AbstractUser
from django.core.cache import cache
from django.db.models import (
    Case,
    DecimalField,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.utils.periodo_utils import obtener_periodo
from ewoa.contabilidad.errors.errores_indicadores_contables import (
    IndicadoresDatoRequeridoError,
    IndicadoresDatosInvalidosError,
    IndicadoresPeriodoError,
    IndicadoresPermissionError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.services.indicadores_contables_constants import (
    CACHE_TTL_INDICADORES,
    PERMISO_VER_INDICADORES,
    PREFIJO_ACTIVO_CORRIENTE,
    PREFIJO_ACTIVOS,
    PREFIJO_BANCOS,
    PREFIJO_CARTERA,
    PREFIJO_CLASE_COSTOS,
    PREFIJO_CLASE_GASTOS,
    PREFIJO_CLASE_INGRESOS,
    PREFIJO_COSTOS_VENTA,
    PREFIJO_DISPONIBLE,
    PREFIJO_GASTOS_OPERACIONALES,
    PREFIJO_IMPUESTOS_Y_CIERRE,
    PREFIJO_INGRESOS_OPERACIONALES,
    PREFIJO_IVA,
    PREFIJO_IVA_DESCONTABLE,
    PREFIJO_IVA_GENERADO,
    PREFIJO_OTROS_INGRESOS,
    PREFIJO_PASIVO_CORRIENTE,
    PREFIJO_PASIVOS,
    PREFIJO_PATRIMONIO,
    PREFIJO_PROVEEDORES,
    PREFIJO_RETEFUENTE,
    TARIFA_RENTA_DEFAULT,
    TARIFA_RENTA_ORIGEN,
)
from ewoa.contabilidad.services.indicadores_proyeccion_config_service import (
    IndicadoresProyeccionConfigService,
)
from ewoa.contabilidad.utils.puc_cuenta import filtro_q_cuentas_contables
from ewoa.core.tenant_transaction import resolve_tenant_db_alias


def _d(valor: Decimal | None) -> Decimal:
    return valor if valor is not None else Decimal("0")


def _q2(valor: Decimal) -> Decimal:
    return _d(valor).quantize(Decimal("0.01"))


def _money(valor: Decimal) -> float:
    """JSON number (fase 1). Precisión Decimal interna hasta serializar."""
    return float(_q2(valor))


def _positivo(valor: Decimal) -> Decimal:
    """Magnitud operativa (|x|) para saldos de naturaleza crédito (pasivos, etc.)."""
    return abs(_d(valor))


def _no_negativo(valor: Decimal) -> Decimal:
    """Clamp a ≥ 0: no invierte netos negativos (reversos/ajustes del período)."""
    valor = _d(valor)
    return valor if valor > 0 else Decimal("0")


class IndicadoresContablesService:
    """Casos de uso del tablero Indicadores (contabilidad)."""

    @staticmethod
    def validar_permiso(user: AbstractUser | None) -> None:
        if user is None or not getattr(user, "is_authenticated", False):
            raise IndicadoresPermissionError()
        # Solo superuser o permiso dedicado (staff genérico no basta).
        if getattr(user, "is_superuser", False):
            return
        if user.has_perm(PERMISO_VER_INDICADORES):
            return
        raise IndicadoresPermissionError()

    @classmethod
    def resolver_periodo(
        cls,
        *,
        anio: int | None = None,
        mes: int | None = None,
    ) -> tuple[int, int]:
        """
        Resuelve año/mes del tablero.

        Si no se envían, usa el período abierto más reciente (mes 1–12).
        """
        if anio is not None or mes is not None:
            if anio is None:
                raise IndicadoresDatoRequeridoError("anio")
            if mes is None:
                raise IndicadoresDatoRequeridoError("mes")
            try:
                anio_i, mes_i = int(anio), int(mes)
            except (TypeError, ValueError) as exc:
                raise IndicadoresDatosInvalidosError(
                    "El período no es válido.",
                    field="periodo",
                ) from exc
            if mes_i < 1 or mes_i > 12:
                raise IndicadoresDatosInvalidosError(
                    "El mes debe estar entre 1 y 12.",
                    field="mes",
                )
            if obtener_periodo(anio_i, mes_i) is None:
                raise IndicadoresPeriodoError()
            return anio_i, mes_i

        periodo = (
            Periodo.objects.filter(
                estado=EstadoPeriodoChoices.ABIERTO,
                mes__gte=1,
                mes__lte=12,
            )
            .order_by("-anio", "-mes")
            .first()
        )
        if periodo is None:
            raise IndicadoresPeriodoError(
                "No hay un período operativo abierto para calcular indicadores."
            )
        return int(periodo.anio), int(periodo.mes)

    @classmethod
    def _cache_key(
        cls,
        bloque: str,
        anio: int,
        mes: int,
        *,
        user: AbstractUser | None = None,
    ) -> str:
        db_alias = resolve_tenant_db_alias(user)
        return f"contabilidad:indicadores:{db_alias}:{bloque}:{anio}:{mes:02d}"

    @classmethod
    def invalidar_cache_periodo(
        cls,
        anio: int,
        mes: int,
        *,
        user: AbstractUser | None = None,
        db_alias: str | None = None,
    ) -> None:
        """Invalida bloques del tablero afectados por movimientos contables."""
        alias = db_alias or resolve_tenant_db_alias(user)
        for bloque in ("documentos_descuadrados", "resumen"):
            cache.delete(f"contabilidad:indicadores:{alias}:{bloque}:{anio}:{mes:02d}")

    @classmethod
    def _get_or_compute(
        cls,
        bloque: str,
        anio: int,
        mes: int,
        factory,
        *,
        user: AbstractUser | None = None,
        cache_suffix: str = "",
    ) -> dict[str, Any]:
        key = cls._cache_key(bloque, anio, mes, user=user)
        if cache_suffix:
            key = f"{key}:{cache_suffix}"
        cached = cache.get(key)
        if cached is not None:
            return dict(cached)
        payload = factory()
        cache.set(key, payload, CACHE_TTL_INDICADORES)
        return dict(payload)

    @classmethod
    def _qs_periodo(cls, anio: int, mes: int):
        """Solo cuentas detalle: evita doble conteo mayor + detalle por startswith."""
        return SaldoContable.objects.filter(
            anio=anio,
            mes=mes,
            cuenta_contable__tipo_cuenta=TipoCuentaChoices.DETALLE,
        )

    @classmethod
    def _q_prefijos(cls, prefijos: Sequence[str]) -> Q:
        q = Q()
        for p in prefijos:
            q |= Q(cuenta_contable__cuenta_contable__startswith=p)
        return q

    @classmethod
    def _filtro_cuentas(
        cls,
        prefijos: Sequence[str] | None = None,
        *,
        cuenta_ids: Sequence[int] | None = None,
    ) -> Q:
        if cuenta_ids:
            return filtro_q_cuentas_contables(tuple(cuenta_ids))
        return cls._q_prefijos(prefijos or ())

    @classmethod
    def _agregar_saldo_final(
        cls,
        anio: int,
        mes: int,
        prefijos: Sequence[str] | None = None,
        *,
        cuenta_ids: Sequence[int] | None = None,
    ) -> Decimal:
        """Suma ``saldo_anterior + débitos − créditos`` (criterio informes de saldos)."""
        expr = ExpressionWrapper(
            F("saldo_anterior") + F("total_debitos") - F("total_creditos"),
            output_field=DecimalField(max_digits=21, decimal_places=6),
        )
        agg = (
            cls._qs_periodo(anio, mes)
            .filter(cls._filtro_cuentas(prefijos, cuenta_ids=cuenta_ids))
            .aggregate(total=Coalesce(Sum(expr), Decimal("0")))
        )
        return _d(agg["total"])

    @classmethod
    def _agregar_movimientos(
        cls,
        anio: int,
        mes: int,
        prefijos: Sequence[str] | None = None,
        *,
        cuenta_ids: Sequence[int] | None = None,
    ) -> tuple[Decimal, Decimal]:
        agg = (
            cls._qs_periodo(anio, mes)
            .filter(cls._filtro_cuentas(prefijos, cuenta_ids=cuenta_ids))
            .aggregate(
                debitos=Coalesce(Sum("total_debitos"), Decimal("0")),
                creditos=Coalesce(Sum("total_creditos"), Decimal("0")),
            )
        )
        return _d(agg["debitos"]), _d(agg["creditos"])

    @classmethod
    def _neto_credito_periodo(
        cls,
        anio: int,
        mes: int,
        prefijos: Sequence[str] | None = None,
        *,
        cuenta_ids: Sequence[int] | None = None,
    ) -> Decimal:
        """Cuentas de naturaleza crédito (ingresos / IVA generado): créditos − débitos."""
        deb, cred = cls._agregar_movimientos(anio, mes, prefijos, cuenta_ids=cuenta_ids)
        return cred - deb

    @classmethod
    def _neto_debito_periodo(
        cls,
        anio: int,
        mes: int,
        prefijos: Sequence[str] | None = None,
        *,
        cuenta_ids: Sequence[int] | None = None,
    ) -> Decimal:
        """Cuentas de naturaleza débito (costos / gastos / IVA descontable): débitos − créditos."""
        deb, cred = cls._agregar_movimientos(anio, mes, prefijos, cuenta_ids=cuenta_ids)
        return deb - cred

    @classmethod
    def _periodo_meta(cls, anio: int, mes: int) -> dict[str, Any]:
        return {"anio": anio, "mes": mes, "periodo": f"{mes:02d}/{anio}"}

    # ---------- Bloques ----------

    @classmethod
    def estado_resultados(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            # HU: ingresos = créditos − débitos del período (grupo 41)
            ingresos = cls._neto_credito_periodo(
                anio_i, mes_i, PREFIJO_INGRESOS_OPERACIONALES
            )
            # Costos/gastos: débitos − créditos del período (no saldo_anterior).
            # Clamp a 0 (no abs): un neto negativo por reversos no debe inflar egresos.
            costos = _no_negativo(
                cls._neto_debito_periodo(anio_i, mes_i, PREFIJO_COSTOS_VENTA)
            )
            gastos = _no_negativo(
                cls._neto_debito_periodo(anio_i, mes_i, PREFIJO_GASTOS_OPERACIONALES)
            )
            otros_ingresos = cls._neto_credito_periodo(
                anio_i, mes_i, PREFIJO_OTROS_INGRESOS
            )
            # 54/59: no se re-resta el 53 (ya está en gastos operacionales)
            impuestos_y_cierre = _no_negativo(
                cls._neto_debito_periodo(anio_i, mes_i, PREFIJO_IMPUESTOS_Y_CIERRE)
            )

            utilidad_bruta = ingresos - costos
            utilidad_operacional = utilidad_bruta - gastos
            utilidad_neta = utilidad_operacional + otros_ingresos - impuestos_y_cierre

            return {
                **cls._periodo_meta(anio_i, mes_i),
                "ingresos_operacionales": _money(ingresos),
                "costos_de_venta": _money(costos),
                "gastos_operacionales": _money(gastos),
                "utilidad_bruta": _money(utilidad_bruta),
                "utilidad_operacional": _money(utilidad_operacional),
                "otros_ingresos": _money(otros_ingresos),
                "impuestos_y_otros_gastos": _money(impuestos_y_cierre),
                "utilidad_neta": _money(utilidad_neta),
                "criterio_periodo": "movimientos_mes",
                "series": [
                    {
                        "clave": "ingresos_operacionales",
                        "label": "Ingresos operacionales",
                        "valor": _money(ingresos),
                    },
                    {
                        "clave": "costos_de_venta",
                        "label": "Costos de venta",
                        "valor": _money(costos),
                    },
                    {
                        "clave": "gastos_operacionales",
                        "label": "Gastos operacionales",
                        "valor": _money(gastos),
                    },
                    {
                        "clave": "utilidad_bruta",
                        "label": "Utilidad bruta",
                        "valor": _money(utilidad_bruta),
                    },
                    {
                        "clave": "utilidad_operacional",
                        "label": "Utilidad operacional",
                        "valor": _money(utilidad_operacional),
                    },
                    {
                        "clave": "utilidad_neta",
                        "label": "Utilidad neta",
                        "valor": _money(utilidad_neta),
                    },
                ],
            }

        return cls._get_or_compute(
            "estado_resultados", anio_i, mes_i, _build, user=user
        )

    @classmethod
    def balance_general(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            # Activos (débito): saldo final suele ≥ 0
            activos = cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_ACTIVOS)
            # Pasivo/patrimonio (crédito): saldo contable suele ser negativo → abs
            pasivos = _positivo(
                cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_PASIVOS)
            )
            patrimonio = _positivo(
                cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_PATRIMONIO)
            )
            activo_corr = cls._agregar_saldo_final(
                anio_i, mes_i, PREFIJO_ACTIVO_CORRIENTE
            )
            pasivo_corr = _positivo(
                cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_PASIVO_CORRIENTE)
            )
            capital_trabajo = activo_corr - pasivo_corr
            endeudamiento = (
                (pasivos / activos * Decimal("100")) if activos > 0 else Decimal("0")
            )
            return {
                **cls._periodo_meta(anio_i, mes_i),
                "activos_totales": _money(activos),
                "pasivos_totales": _money(pasivos),
                "patrimonio": _money(patrimonio),
                "capital_de_trabajo": _money(capital_trabajo),
                "nivel_endeudamiento_pct": float(_q2(endeudamiento)),
                "criterio_endeudamiento": "pasivos_totales / activos_totales × 100",
                "pie": [
                    {"clave": "activos", "label": "Activos", "valor": _money(activos)},
                    {"clave": "pasivos", "label": "Pasivos", "valor": _money(pasivos)},
                    {
                        "clave": "patrimonio",
                        "label": "Patrimonio",
                        "valor": _money(patrimonio),
                    },
                ],
            }

        return cls._get_or_compute("balance_general", anio_i, mes_i, _build, user=user)

    @classmethod
    def flujo_caja(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            entradas, salidas = cls._agregar_movimientos(
                anio_i, mes_i, PREFIJO_DISPONIBLE
            )
            flujo_neto = entradas - salidas
            return {
                **cls._periodo_meta(anio_i, mes_i),
                "entradas_efectivo": _money(entradas),
                "salidas_efectivo": _money(salidas),
                "flujo_neto": _money(flujo_neto),
                "criterio": "movimientos_grupo_11",
                "criterio_descripcion": (
                    "Débitos y créditos brutos del grupo 11 (disponible). "
                    "Incluye traslados entre bancos y ajustes; no es flujo de caja operativo."
                ),
                "flujo": [
                    {
                        "clave": "entradas",
                        "label": "Entradas",
                        "valor": _money(entradas),
                    },
                    {"clave": "salidas", "label": "Salidas", "valor": _money(salidas)},
                    {
                        "clave": "neto",
                        "label": "Flujo neto",
                        "valor": _money(flujo_neto),
                    },
                ],
            }

        return cls._get_or_compute("flujo_caja", anio_i, mes_i, _build, user=user)

    @classmethod
    def proyeccion_impuestos(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            iva_cuenta_ids = IndicadoresProyeccionConfigService.resolver_cuenta_ids(
                "iva"
            )
            retefuente_cuenta_ids = (
                IndicadoresProyeccionConfigService.resolver_cuenta_ids("retefuente")
            )
            renta_cuenta_ids = IndicadoresProyeccionConfigService.resolver_cuenta_ids(
                "renta"
            )

            if iva_cuenta_ids:
                generado_ids, descontable_ids, otros_ids = (
                    IndicadoresProyeccionConfigService.clasificar_cuentas_iva(
                        iva_cuenta_ids
                    )
                )
                iva_generado = _no_negativo(
                    cls._neto_credito_periodo(
                        anio_i, mes_i, cuenta_ids=generado_ids or None
                    )
                    if generado_ids
                    else Decimal("0")
                )
                iva_descontable = _no_negativo(
                    cls._neto_debito_periodo(
                        anio_i, mes_i, cuenta_ids=descontable_ids or None
                    )
                    if descontable_ids
                    else Decimal("0")
                )
                if iva_generado == 0 and iva_descontable == 0 and otros_ids:
                    iva_saldo = cls._agregar_saldo_final(
                        anio_i, mes_i, cuenta_ids=otros_ids
                    )
                    iva_a_pagar = iva_saldo if iva_saldo < 0 else Decimal("0")
                    iva_a_favor = iva_saldo if iva_saldo > 0 else Decimal("0")
                elif iva_generado == 0 and iva_descontable == 0:
                    iva_saldo = cls._agregar_saldo_final(
                        anio_i, mes_i, cuenta_ids=iva_cuenta_ids
                    )
                    iva_a_pagar = iva_saldo if iva_saldo < 0 else Decimal("0")
                    iva_a_favor = iva_saldo if iva_saldo > 0 else Decimal("0")
                else:
                    iva_neto = iva_generado - iva_descontable
                    iva_a_pagar = -iva_neto if iva_neto > 0 else Decimal("0")
                    iva_a_favor = abs(iva_neto) if iva_neto < 0 else Decimal("0")
            else:
                # IVA generado (ventas 240805*) − IVA descontable (compras 240810*/240815*).
                # Clamp a 0 (no abs): devoluciones/ajustes no deben invertir el neto.
                iva_generado = _no_negativo(
                    cls._neto_credito_periodo(anio_i, mes_i, PREFIJO_IVA_GENERADO)
                )
                iva_descontable = _no_negativo(
                    cls._neto_debito_periodo(anio_i, mes_i, PREFIJO_IVA_DESCONTABLE)
                )
                iva_neto = iva_generado - iva_descontable
                # Si no hay subcuentas tipificadas, cae al saldo neto 2408*
                if iva_generado == 0 and iva_descontable == 0:
                    iva_saldo = cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_IVA)
                    # Signo contable pasivo: negativo = por pagar, positivo = a favor.
                    iva_a_pagar = iva_saldo if iva_saldo < 0 else Decimal("0")
                    iva_a_favor = iva_saldo if iva_saldo > 0 else Decimal("0")
                else:
                    iva_a_pagar = -iva_neto if iva_neto > 0 else Decimal("0")
                    iva_a_favor = abs(iva_neto) if iva_neto < 0 else Decimal("0")

            if retefuente_cuenta_ids:
                retefuente = cls._agregar_saldo_final(
                    anio_i, mes_i, cuenta_ids=retefuente_cuenta_ids
                )
            else:
                retefuente = cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_RETEFUENTE)

            if renta_cuenta_ids:
                ingresos_ids, gastos_ids, costos_ids = (
                    IndicadoresProyeccionConfigService.clasificar_cuentas_renta(
                        renta_cuenta_ids
                    )
                )
                ingresos_clase = (
                    cls._neto_credito_periodo(anio_i, mes_i, cuenta_ids=ingresos_ids)
                    if ingresos_ids
                    else Decimal("0")
                )
                gastos_clase = _no_negativo(
                    cls._neto_debito_periodo(anio_i, mes_i, cuenta_ids=gastos_ids)
                    if gastos_ids
                    else Decimal("0")
                )
                costos_clase = _no_negativo(
                    cls._neto_debito_periodo(anio_i, mes_i, cuenta_ids=costos_ids)
                    if costos_ids
                    else Decimal("0")
                )
            else:
                # Utilidad fiscal aprox. HU: grupos 4, 5, 6, 7 (movimientos del período)
                ingresos_clase = cls._neto_credito_periodo(
                    anio_i, mes_i, PREFIJO_CLASE_INGRESOS
                )
                gastos_clase = _no_negativo(
                    cls._neto_debito_periodo(anio_i, mes_i, PREFIJO_CLASE_GASTOS)
                )
                costos_clase = _no_negativo(
                    cls._neto_debito_periodo(anio_i, mes_i, PREFIJO_CLASE_COSTOS)
                )

            utilidad_fiscal = ingresos_clase - gastos_clase - costos_clase
            base_renta = utilidad_fiscal if utilidad_fiscal > 0 else Decimal("0")
            tarifa = Decimal(str(TARIFA_RENTA_DEFAULT))
            renta = _q2(base_renta * tarifa)

            return {
                **cls._periodo_meta(anio_i, mes_i),
                "iva_generado": _money(iva_generado),
                "iva_descontable": _money(iva_descontable),
                "iva_proyectado_a_pagar": _money(iva_a_pagar),
                "iva_saldo_a_favor": _money(iva_a_favor),
                "retencion_fuente_por_pagar": _money(retefuente),
                "utilidad_fiscal": _money(utilidad_fiscal),
                "base_renta": _money(base_renta),
                "tarifa_renta": float(tarifa),
                "tarifa_origen": TARIFA_RENTA_ORIGEN,
                "impuesto_renta_proyectado": _money(renta),
                "impuesto_renta_estimado": True,
                "prefijos_tributarios": {
                    "iva": list(PREFIJO_IVA),
                    "iva_generado": list(PREFIJO_IVA_GENERADO),
                    "iva_descontable": list(PREFIJO_IVA_DESCONTABLE),
                    "retefuente": list(PREFIJO_RETEFUENTE),
                    "renta": list(PREFIJO_CLASE_INGRESOS)
                    + list(PREFIJO_CLASE_GASTOS)
                    + list(PREFIJO_CLASE_COSTOS),
                },
                "nota_prefijos_tributarios": (
                    "Prefijos PUC Oceanic (fase 1). Otras tipificaciones pueden "
                    "dar IVA/retefuente en 0; parametrización por tenant en fase 2."
                ),
                "proyeccion_ica": None,
                "proyeccion_ica_pendiente": True,
                "proyeccion_ica_motivo": "Fórmula ICA no definida en HU-IND-001.",
                "items": [
                    {
                        "clave": "iva",
                        "label": "IVA proyectado a pagar",
                        "valor": _money(iva_a_pagar),
                    },
                    {
                        "clave": "retefuente",
                        "label": "Retención fuente por pagar",
                        "valor": _money(retefuente),
                    },
                    {
                        "clave": "renta",
                        "label": "Impuesto de renta proyectado (estimado)",
                        "valor": _money(renta),
                    },
                    {
                        "clave": "ica",
                        "label": "Proyección ICA",
                        "valor": None,
                        "pendiente": True,
                    },
                ],
            }

        return cls._get_or_compute(
            "proyeccion_impuestos",
            anio_i,
            mes_i,
            _build,
            user=user,
            cache_suffix=f"pc{IndicadoresProyeccionConfigService.revision()}",
        )

    @classmethod
    def cartera(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            total = cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_CARTERA)
            return {
                **cls._periodo_meta(anio_i, mes_i),
                "cartera_total": _money(total),
                "origen": "saldo_contable_grupo_13",
                "limite": "solo_puc",
                "nota": (
                    "Fase 1: saldo contable grupo 13. No cruza CxC "
                    "(facturas, vencimientos, abonos)."
                ),
            }

        return cls._get_or_compute("cartera", anio_i, mes_i, _build, user=user)

    @classmethod
    def cuentas_por_pagar(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            total = _positivo(
                cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_PROVEEDORES)
            )
            return {
                **cls._periodo_meta(anio_i, mes_i),
                "saldo_proveedores": _money(total),
                "origen": "saldo_contable_grupo_22",
                "limite": "solo_puc",
                "nota": (
                    "Fase 1: saldo contable grupo 22. No cruza CxP "
                    "(facturas, vencimientos, abonos)."
                ),
            }

        return cls._get_or_compute(
            "cuentas_por_pagar", anio_i, mes_i, _build, user=user
        )

    @classmethod
    def saldos_bancarios(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            bancos = cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_BANCOS)
            disponible = cls._agregar_saldo_final(anio_i, mes_i, PREFIJO_DISPONIBLE)
            return {
                **cls._periodo_meta(anio_i, mes_i),
                "saldo_contable_bancos": _money(bancos),
                "saldo_disponible_grupo_11": _money(disponible),
                "origen_bancos": "saldo_contable_1110_1120",
            }

        return cls._get_or_compute("saldos_bancarios", anio_i, mes_i, _build, user=user)

    @classmethod
    def _qs_documentos_descuadrados(cls, anio: int, mes: int):
        """
        Descuadre según suma real de ítems (no solo cabecera).

        La cabecera puede quedar desactualizada; el tablero debe reflejar
        el estado contable real del comprobante.
        """
        decimal_out = DecimalField(max_digits=20, decimal_places=6)
        items_agg = (
            DocumentoCtItem.objects.filter(documento_id=OuterRef("pk"))
            .values("documento_id")
            .annotate(
                sum_debitos=Coalesce(
                    Sum(
                        Case(
                            When(
                                debito_credito=DebitoCreditoChoices.DEBITO,
                                then=F("valor_movimiento"),
                            ),
                            default=Value(Decimal("0")),
                            output_field=decimal_out,
                        )
                    ),
                    Decimal("0"),
                ),
                sum_creditos=Coalesce(
                    Sum(
                        Case(
                            When(
                                debito_credito=DebitoCreditoChoices.CREDITO,
                                then=F("valor_movimiento"),
                            ),
                            default=Value(Decimal("0")),
                            output_field=decimal_out,
                        )
                    ),
                    Decimal("0"),
                ),
            )
            .values("sum_debitos", "sum_creditos")
        )
        return (
            DocumentoCt.objects.filter(
                anio=anio,
                mes=mes,
                anulado=False,
            )
            .annotate(
                sum_debitos=Coalesce(
                    Subquery(items_agg.values("sum_debitos")[:1]),
                    Decimal("0"),
                    output_field=decimal_out,
                ),
                sum_creditos=Coalesce(
                    Subquery(items_agg.values("sum_creditos")[:1]),
                    Decimal("0"),
                    output_field=decimal_out,
                ),
            )
            .exclude(sum_debitos=F("sum_creditos"))
            .exclude(sum_debitos=Decimal("0"), sum_creditos=Decimal("0"))
        )

    @classmethod
    def documentos_descuadrados(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            qs = cls._qs_documentos_descuadrados(anio_i, mes_i)
            cantidad = qs.count()
            muestra = list(
                qs.annotate(
                    tipo_de_documento_desc=F("tipo_comprobante__descripcion"),
                )
                .order_by("-id")
                .values(
                    "id",
                    "prefijo",
                    "numero_documento",
                    "sum_debitos",
                    "sum_creditos",
                    "tipo_comprobante_id",
                    "tipo_de_documento_desc",
                )[:20]
            )
            for row in muestra:
                row["total_debitos"] = float(row.pop("sum_debitos") or 0)
                row["total_creditos"] = float(row.pop("sum_creditos") or 0)
                row["diferencia"] = round(
                    abs(row["total_debitos"] - row["total_creditos"]), 2
                )
            return {
                **cls._periodo_meta(anio_i, mes_i),
                "cantidad_documentos_descuadrados": cantidad,
                "muestra": muestra,
            }

        return cls._get_or_compute(
            "documentos_descuadrados", anio_i, mes_i, _build, user=user
        )

    @classmethod
    def resumen(
        cls, user: AbstractUser, *, anio: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        """
        Carga diferida de cabecera: números principales de las 8 cartas.

        El front pide detalle/gráficos con los endpoints por bloque.
        """
        cls.validar_permiso(user)
        anio_i, mes_i = cls.resolver_periodo(anio=anio, mes=mes)

        def _build() -> dict[str, Any]:
            pyg = cls.estado_resultados(user, anio=anio_i, mes=mes_i)
            bal = cls.balance_general(user, anio=anio_i, mes=mes_i)
            flujo = cls.flujo_caja(user, anio=anio_i, mes=mes_i)
            imp = cls.proyeccion_impuestos(user, anio=anio_i, mes=mes_i)
            cartera = cls.cartera(user, anio=anio_i, mes=mes_i)
            cxp = cls.cuentas_por_pagar(user, anio=anio_i, mes=mes_i)
            bancos = cls.saldos_bancarios(user, anio=anio_i, mes=mes_i)
            docs = cls.documentos_descuadrados(user, anio=anio_i, mes=mes_i)

            return {
                **cls._periodo_meta(anio_i, mes_i),
                "cache_ttl_segundos": CACHE_TTL_INDICADORES,
                "cache_nota": (
                    f"Los indicadores se cachean hasta {CACHE_TTL_INDICADORES} s "
                    "por tenant; no asuma tiempo real tras registrar comprobantes."
                ),
                "tarjetas": {
                    "estado_resultados": {
                        "utilidad_neta": pyg["utilidad_neta"],
                        "utilidad_operacional": pyg["utilidad_operacional"],
                        "ingresos_operacionales": pyg["ingresos_operacionales"],
                    },
                    "balance_general": {
                        "activos_totales": bal["activos_totales"],
                        "pasivos_totales": bal["pasivos_totales"],
                        "patrimonio": bal["patrimonio"],
                        "nivel_endeudamiento_pct": bal["nivel_endeudamiento_pct"],
                        "capital_de_trabajo": bal["capital_de_trabajo"],
                    },
                    "flujo_caja": {
                        "flujo_neto": flujo["flujo_neto"],
                        "entradas_efectivo": flujo["entradas_efectivo"],
                        "salidas_efectivo": flujo["salidas_efectivo"],
                        "criterio": flujo["criterio"],
                    },
                    "proyeccion_impuestos": {
                        "iva_proyectado_a_pagar": imp["iva_proyectado_a_pagar"],
                        "iva_generado": imp["iva_generado"],
                        "iva_descontable": imp["iva_descontable"],
                        "retencion_fuente_por_pagar": imp["retencion_fuente_por_pagar"],
                        "impuesto_renta_proyectado": imp["impuesto_renta_proyectado"],
                        "impuesto_renta_estimado": True,
                        "tarifa_origen": imp["tarifa_origen"],
                        "proyeccion_ica": None,
                    },
                    "cartera": {
                        "cartera_total": cartera["cartera_total"],
                        "origen": cartera["origen"],
                        "limite": cartera["limite"],
                    },
                    "cuentas_por_pagar": {
                        "saldo_proveedores": cxp["saldo_proveedores"],
                        "origen": cxp["origen"],
                        "limite": cxp["limite"],
                    },
                    "saldos_bancarios": {
                        "saldo_contable_bancos": bancos["saldo_contable_bancos"]
                    },
                    "documentos_descuadrados": {
                        "cantidad": docs["cantidad_documentos_descuadrados"]
                    },
                },
            }

        return cls._get_or_compute("resumen", anio_i, mes_i, _build, user=user)
