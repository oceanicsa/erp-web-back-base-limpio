"""Utilidades compartidas para informes contables basados en cte_saldo_contable."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable

from django.db.models import Q

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.models.tercero import Tercero
from ewoa.common.utils.periodo_utils import obtener_periodo
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.services.balance_prueba_service import (
    BalancePruebaParams,
    BalancePruebaService,
    ClaseBalancePrueba,
)
from ewoa.contabilidad.utils.puc_cuenta import cuenta_visible_nivel
from ewoa.utils.request_parsers import parse_bool_param


@dataclass
class PeriodoPunto:
    anio: int
    mes: int

    def clave(self) -> int:
        return self.anio * 100 + self.mes


@dataclass
class InformeSaldosParams:
    periodo_inicial: PeriodoPunto
    periodo_final: PeriodoPunto
    presentacion: str
    presentacion_nivel: int | None
    saldos_terceros: bool
    mostrar_saldos_cero: bool
    clase: str = "T"
    clases_permitidas: tuple[str, ...] = ("1", "2", "3", "4", "5", "6", "7", "8", "9")


@dataclass
class SaldoAgg:
    saldo_anterior: Decimal = Decimal("0")
    debitos: Decimal = Decimal("0")
    creditos: Decimal = Decimal("0")
    saldo_final: Decimal = Decimal("0")

    def __iadd__(self, other: SaldoAgg) -> SaldoAgg:
        self.saldo_anterior += other.saldo_anterior
        self.debitos += other.debitos
        self.creditos += other.creditos
        self.saldo_final += other.saldo_final
        return self


@dataclass
class FilaInformeSaldos:
    cuenta: str
    nombre_cuenta: str
    indent: int
    es_tercero: bool = False
    nit: str = ""
    nit_descripcion: str = ""
    saldo_final: Decimal = Decimal("0")
    tipo_cuenta: str = TipoCuentaChoices.MAYOR
    hijos: list[FilaInformeSaldos] = field(default_factory=list)


class InformeContableSaldosService:
    """Agregación de saldos, árbol PUC y filtros de presentación."""

    PRESENTACIONES_VALIDAS = frozenset(
        {"T", "M", "D", "N1", "N2", "N3", "N4", "N5", "N6"}
    )

    @staticmethod
    def _parse_periodo_punto(query_params, prefijo: str) -> PeriodoPunto | None:
        anio = query_params.get(f"{prefijo}[anio]") or query_params.get(
            f"{prefijo}_anio"
        )
        mes = query_params.get(f"{prefijo}[mes]") or query_params.get(f"{prefijo}_mes")
        if anio is None or mes is None:
            return None
        try:
            return PeriodoPunto(anio=int(anio), mes=int(mes))
        except (TypeError, ValueError):
            return None

    @classmethod
    def params_desde_query(
        cls,
        query_params,
        *,
        clases_permitidas: tuple[str, ...] | None = None,
    ) -> InformeSaldosParams:
        periodo_inicial = cls._parse_periodo_punto(query_params, "periodo_inicial")
        periodo_final = cls._parse_periodo_punto(query_params, "periodo_final")
        if periodo_inicial is None:
            raise ValueError("periodo_inicial")
        if periodo_final is None:
            raise ValueError("periodo_final")

        presentacion = (query_params.get("presentacion") or "T").strip().upper()
        if presentacion not in cls.PRESENTACIONES_VALIDAS:
            raise ValueError("presentacion")

        presentacion_nivel = None
        if presentacion.startswith("N") and len(presentacion) == 2:
            presentacion_nivel = int(presentacion[1])

        return InformeSaldosParams(
            periodo_inicial=periodo_inicial,
            periodo_final=periodo_final,
            presentacion=presentacion,
            presentacion_nivel=presentacion_nivel,
            saldos_terceros=parse_bool_param(
                query_params, "saldos_terceros", default=False
            ),
            mostrar_saldos_cero=parse_bool_param(
                query_params, "mostrar_saldos_cero", default=False
            ),
            clases_permitidas=clases_permitidas
            or ("1", "2", "3", "4", "5", "6", "7", "8", "9"),
        )

    @staticmethod
    def validar_periodos(params: InformeSaldosParams) -> None:
        if params.periodo_inicial.clave() > params.periodo_final.clave():
            raise ValueError("rango_periodo")
        for punto in (params.periodo_inicial, params.periodo_final):
            if obtener_periodo(punto.anio, punto.mes) is None:
                raise PeriodoNotFoundError()

    @staticmethod
    def _meses_en_rango(
        inicial: PeriodoPunto, final: PeriodoPunto
    ) -> list[tuple[int, int]]:
        meses: list[tuple[int, int]] = []
        anio, mes = inicial.anio, inicial.mes
        while (anio, mes) <= (final.anio, final.mes):
            meses.append((anio, mes))
            mes += 1
            if mes > 12:
                mes = 1
                anio += 1
        return meses

    @staticmethod
    def _cuenta_en_clases(cuenta: PlanDeCuentas, clases: tuple[str, ...]) -> bool:
        codigo = cuenta.cuenta_contable or ""
        return bool(codigo) and codigo[0] in clases

    @classmethod
    def _cuenta_visible(
        cls, cuenta: PlanDeCuentas, params: InformeSaldosParams
    ) -> bool:
        if not cls._cuenta_en_clases(cuenta, params.clases_permitidas):
            return False
        presentacion = params.presentacion
        if presentacion == "T":
            return True
        if presentacion == "M":
            return cuenta.tipo_cuenta == TipoCuentaChoices.MAYOR
        if presentacion == "D":
            return cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE
        if params.presentacion_nivel is not None:
            return cuenta_visible_nivel(
                cuenta.cuenta_contable, params.presentacion_nivel
            )
        return True

    @classmethod
    def _agregar_saldos(
        cls,
        params: InformeSaldosParams,
        cuenta_ids: set[int],
    ) -> dict[tuple[int, int | None], SaldoAgg]:
        meses = cls._meses_en_rango(params.periodo_inicial, params.periodo_final)
        if not meses:
            return {}

        filtro_meses = Q()
        for anio, mes in meses:
            filtro_meses |= Q(anio=anio, mes=mes)

        qs = SaldoContable.objects.filter(
            filtro_meses,
            cuenta_contable_id__in=cuenta_ids,
        ).select_related("tercero", "cuenta_contable")

        agg: dict[tuple[int, int | None], SaldoAgg] = {}
        primer_mes = meses[0]

        for row in qs.iterator():
            cuenta_id = row.cuenta_contable_id
            periodo_key = (row.anio, row.mes)

            def _acumular(bucket: SaldoAgg) -> None:
                if periodo_key == primer_mes:
                    bucket.saldo_anterior += row.saldo_anterior
                bucket.debitos += row.total_debitos
                bucket.creditos += row.total_creditos

            _acumular(agg.setdefault((cuenta_id, None), SaldoAgg()))

            if params.saldos_terceros and row.tercero_id is not None:
                _acumular(agg.setdefault((cuenta_id, row.tercero_id), SaldoAgg()))

        for bucket in agg.values():
            bucket.saldo_final = (
                bucket.saldo_anterior + bucket.debitos - bucket.creditos
            )

        return agg

    @classmethod
    def _params_movimientos(cls, params: InformeSaldosParams) -> BalancePruebaParams:
        presentacion = params.presentacion
        presentacion_nivel = params.presentacion_nivel
        if (
            presentacion.startswith("N")
            and len(presentacion) == 2
            and presentacion[1].isdigit()
        ):
            presentacion_nivel = int(presentacion[1])
            presentacion = "N"
        return BalancePruebaParams(
            periodo_inicial_anio=params.periodo_inicial.anio,
            periodo_inicial_mes=params.periodo_inicial.mes,
            periodo_final_anio=params.periodo_final.anio,
            periodo_final_mes=params.periodo_final.mes,
            presentacion=presentacion,
            presentacion_nivel=presentacion_nivel,
            clase=ClaseBalancePrueba.TODAS,
            saldos_terceros=params.saldos_terceros,
            mostrar_saldos_cero=params.mostrar_saldos_cero,
        )

    @classmethod
    def _agregar_saldos_desde_movimientos(
        cls,
        params: InformeSaldosParams,
        cuenta_ids: set[int],
    ) -> dict[tuple[int, int | None], SaldoAgg]:
        """Agrega saldos desde movimientos vigentes (misma fuente que balance de prueba)."""
        agg_mov = BalancePruebaService._agregar_saldos(cls._params_movimientos(params))
        return {
            key: SaldoAgg(
                saldo_anterior=val.saldo_anterior,
                debitos=val.debitos,
                creditos=val.creditos,
                saldo_final=val.saldo_final,
            )
            for key, val in agg_mov.items()
            if key[0] in cuenta_ids
        }

    @classmethod
    def _rollup_mayores(
        cls,
        cuentas: list[PlanDeCuentas],
        agg: dict[tuple[int, int | None], SaldoAgg],
    ) -> dict[int, SaldoAgg]:
        por_cuenta: dict[int, SaldoAgg] = {}
        hijos_por_padre: dict[int, list[int]] = {}
        for cuenta in cuentas:
            por_cuenta[cuenta.id] = SaldoAgg()
            if cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
                directo = agg.get((cuenta.id, None))
                if directo:
                    por_cuenta[cuenta.id] += directo
            if cuenta.cuenta_padre_id is not None:
                hijos_por_padre.setdefault(cuenta.cuenta_padre_id, []).append(cuenta.id)

        ordenadas = sorted(cuentas, key=lambda c: len(c.cuenta_contable), reverse=True)
        for cuenta in ordenadas:
            for hijo_id in hijos_por_padre.get(cuenta.id, []):
                por_cuenta[cuenta.id] += por_cuenta.get(hijo_id, SaldoAgg())

        return por_cuenta

    @staticmethod
    def _subarbol_tiene_saldo(fila: FilaInformeSaldos) -> bool:
        if fila.saldo_final != 0:
            return True
        return any(
            InformeContableSaldosService._subarbol_tiene_saldo(h) for h in fila.hijos
        )

    @classmethod
    def _filtrar_saldos_cero(
        cls, filas: list[FilaInformeSaldos], params: InformeSaldosParams
    ) -> list[FilaInformeSaldos]:
        if params.mostrar_saldos_cero:
            return filas

        def _filtrar_nodo(nodo: FilaInformeSaldos) -> FilaInformeSaldos | None:
            hijos_filtrados = []
            for hijo in nodo.hijos:
                filtrado = _filtrar_nodo(hijo)
                if filtrado is not None:
                    hijos_filtrados.append(filtrado)

            if nodo.es_tercero:
                return nodo if nodo.saldo_final != 0 else None

            if nodo.tipo_cuenta == TipoCuentaChoices.DETALLE:
                return nodo if nodo.saldo_final != 0 else None

            nodo.hijos = hijos_filtrados
            if cls._subarbol_tiene_saldo(nodo):
                return nodo
            return None

        resultado = []
        for fila in filas:
            filtrada = _filtrar_nodo(fila)
            if filtrada is not None:
                resultado.append(filtrada)
        return resultado

    @classmethod
    def _construir_fila_cuenta(
        cls,
        cuenta: PlanDeCuentas,
        por_cuenta: dict[int, SaldoAgg],
        agg: dict[tuple[int, int | None], SaldoAgg],
        params: InformeSaldosParams,
        hijos_cuentas: list[PlanDeCuentas],
        cuenta_by_id: dict[int, PlanDeCuentas],
        indent: int,
    ) -> FilaInformeSaldos:
        saldo = por_cuenta.get(cuenta.id, SaldoAgg())
        hijos_map: dict[int | None, list[PlanDeCuentas]] = {}
        visible_ids = {c.id for c in hijos_cuentas if cls._cuenta_visible(c, params)}

        def _padre_visible(c: PlanDeCuentas) -> int | None:
            pid = c.cuenta_padre_id
            while pid is not None and pid not in visible_ids:
                padre = cuenta_by_id.get(pid)
                if padre is None:
                    break
                pid = padre.cuenta_padre_id
            return pid

        for hija in hijos_cuentas:
            if hija.id not in visible_ids:
                continue
            hijos_map.setdefault(_padre_visible(hija), []).append(hija)

        hijos_filas: list[FilaInformeSaldos] = []
        for hija in sorted(
            hijos_map.get(cuenta.id, []), key=lambda c: c.cuenta_contable
        ):
            hijos_filas.append(
                cls._construir_fila_cuenta(
                    hija,
                    por_cuenta,
                    agg,
                    params,
                    hijos_cuentas,
                    cuenta_by_id,
                    indent + 1,
                )
            )

        if params.saldos_terceros and cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
            terceros_keys = sorted(
                {
                    tid
                    for (cid, tid), saldo in agg.items()
                    if cid == cuenta.id and tid is not None
                }
            )
            terceros_map = {
                t.id: t for t in Tercero.objects.filter(id__in=terceros_keys)
            }
            for tercero_id in terceros_keys:
                saldo_tercero = agg.get((cuenta.id, tercero_id), SaldoAgg())
                t_obj = terceros_map.get(tercero_id)
                hijos_filas.append(
                    FilaInformeSaldos(
                        cuenta=cuenta.cuenta_contable,
                        nombre_cuenta=t_obj.descripcion if t_obj else "",
                        indent=indent + 1,
                        es_tercero=True,
                        nit=str(t_obj.identificacion) if t_obj else "",
                        nit_descripcion=t_obj.descripcion if t_obj else "",
                        saldo_final=saldo_tercero.saldo_final,
                        tipo_cuenta=TipoCuentaChoices.DETALLE,
                    )
                )

        return FilaInformeSaldos(
            cuenta=cuenta.cuenta_contable,
            nombre_cuenta=cuenta.descripcion,
            indent=indent,
            saldo_final=saldo.saldo_final,
            tipo_cuenta=cuenta.tipo_cuenta,
            hijos=hijos_filas,
        )

    @classmethod
    def _cuentas_para_informe(cls, params: InformeSaldosParams) -> list[PlanDeCuentas]:
        filtro_clases = Q()
        for clase in params.clases_permitidas:
            filtro_clases |= Q(cuenta_contable__startswith=clase)
        return list(
            PlanDeCuentas.objects.filter(filtro_clases).order_by("cuenta_contable")
        )

    @classmethod
    def calcular_filas(
        cls,
        params: InformeSaldosParams,
    ) -> tuple[list[FilaInformeSaldos], dict[str, Decimal]]:
        cuentas = cls._cuentas_para_informe(params)
        cuenta_ids = {c.id for c in cuentas}
        agg = cls._agregar_saldos(params, cuenta_ids)
        cuenta_ids_agg = {cid for (cid, _) in agg.keys()}
        faltantes = cuenta_ids_agg - cuenta_ids
        if faltantes:
            cuentas.extend(PlanDeCuentas.objects.filter(id__in=faltantes))
            cuentas.sort(key=lambda c: c.cuenta_contable)
            cuenta_ids = {c.id for c in cuentas}
        por_cuenta = cls._rollup_mayores(cuentas, agg)
        cuenta_by_id = {c.id: c for c in cuentas}

        raices = [c for c in cuentas if c.cuenta_padre_id is None]
        filas = [
            cls._construir_fila_cuenta(
                raiz, por_cuenta, agg, params, cuentas, cuenta_by_id, indent=0
            )
            for raiz in sorted(raices, key=lambda c: c.cuenta_contable)
        ]
        filas = cls._filtrar_saldos_cero(filas, params)
        grafica = cls._grafica_balance(por_cuenta, cuentas)
        return filas, grafica

    @staticmethod
    def _grafica_balance(
        por_cuenta: dict[int, SaldoAgg],
        cuentas: list[PlanDeCuentas],
    ) -> dict[str, Decimal]:
        def _saldo_clase(codigo: str) -> Decimal:
            cuenta = next((c for c in cuentas if c.cuenta_contable == codigo), None)
            if cuenta is None:
                return Decimal("0")
            return por_cuenta.get(cuenta.id, SaldoAgg()).saldo_final

        return {
            "activo": _saldo_clase("1"),
            "pasivo": _saldo_clase("2"),
            "patrimonio": _saldo_clase("3"),
        }

    @classmethod
    def calcular_estado_resultados(
        cls,
        params: InformeSaldosParams,
    ) -> tuple[list[FilaInformeSaldos], dict[str, Decimal], Decimal]:
        cuentas = cls._cuentas_para_informe(params)
        cuenta_ids = {c.id for c in cuentas}
        agg = cls._agregar_saldos_desde_movimientos(params, cuenta_ids)
        cuenta_ids_agg = {cid for (cid, _) in agg.keys()}
        faltantes = cuenta_ids_agg - cuenta_ids
        if faltantes:
            cuentas.extend(PlanDeCuentas.objects.filter(id__in=faltantes))
            cuentas.sort(key=lambda c: c.cuenta_contable)
            cuenta_ids = {c.id for c in cuentas}
        por_cuenta = cls._rollup_mayores(cuentas, agg)
        cuenta_by_id = {c.id: c for c in cuentas}

        raices = [c for c in cuentas if c.cuenta_padre_id is None]
        filas = [
            cls._construir_fila_cuenta(
                raiz, por_cuenta, agg, params, cuentas, cuenta_by_id, indent=0
            )
            for raiz in sorted(raices, key=lambda c: c.cuenta_contable)
        ]
        filas = cls._filtrar_saldos_cero(filas, params)

        def _saldo_clase(codigo: str) -> Decimal:
            cuenta = next((c for c in cuentas if c.cuenta_contable == codigo), None)
            if cuenta is None:
                return Decimal("0")
            return por_cuenta.get(cuenta.id, SaldoAgg()).saldo_final

        grafica = {
            "ingresos": _saldo_clase("4"),
            "gastos": _saldo_clase("5"),
            "costos_ventas": _saldo_clase("6"),
            "costos_produccion": _saldo_clase("7"),
        }
        # UTILIDAD = 4 − 5 − 6 − 7 (ingresos acreditivos → saldo clase 4 negativo)
        utilidad = (
            -grafica["ingresos"]
            - grafica["gastos"]
            - grafica["costos_ventas"]
            - grafica["costos_produccion"]
        )
        return filas, grafica, utilidad

    @classmethod
    def aplanar_filas(
        cls, filas: Iterable[FilaInformeSaldos]
    ) -> list[FilaInformeSaldos]:
        resultado: list[FilaInformeSaldos] = []

        def _visitar(nodo: FilaInformeSaldos) -> None:
            resultado.append(nodo)
            for hijo in nodo.hijos:
                _visitar(hijo)

        for fila in filas:
            _visitar(fila)
        return resultado

    @staticmethod
    def serializar_fila(fila: FilaInformeSaldos) -> dict[str, Any]:
        return {
            "cuenta": fila.cuenta,
            "nombre_cuenta": fila.nombre_cuenta,
            "indent": fila.indent,
            "es_tercero": fila.es_tercero,
            "nit": fila.nit,
            "nit_descripcion": fila.nit_descripcion,
            "saldo_final": float(fila.saldo_final),
            "hijos": [
                InformeContableSaldosService.serializar_fila(h) for h in fila.hijos
            ],
        }
