"""Servicio del informe balance de prueba (JSON / PDF)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.utils.periodo_utils import filtro_rango_periodos, obtener_periodo
from ewoa.contabilidad.errors.errores_informe_balance_prueba import (
    BalancePruebaDatoRequeridoError,
    BalancePruebaDatosInvalidosError,
    BalancePruebaPermissionError,
)
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.utils.movimiento_contable import filtro_q_movimientos_vigentes
from ewoa.contabilidad.utils.puc_cuenta import cuenta_visible_nivel, nivel_cuenta_puc
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.request_parsers import parse_bool_param

logger = logging.getLogger(__name__)

_DC_FIELD = DecimalField(max_digits=20, decimal_places=6)
_ZERO = Value(Decimal("0"), output_field=_DC_FIELD)

_NIVELES_LONGITUD = (1, 2, 4, 6, 8, 10)  # compat tests; usar nivel_cuenta_puc


class PresentacionBalancePrueba:
    """Códigos del parámetro ``presentacion``."""

    TODAS = "T"
    MAYORES = "M"
    DETALLE = "D"
    NIVEL = "N"

    BASICAS = frozenset({TODAS, MAYORES, DETALLE})
    NIVELES_VALIDOS = frozenset(range(1, 7))


class ClaseBalancePrueba:
    """Códigos del parámetro ``clase`` (T = todo el PUC, 1-9 = prefijo)."""

    TODAS = "T"
    DIGITOS_VALIDOS = frozenset({"1", "2", "3", "4", "5", "6", "7", "8", "9"})
    VALIDAS = frozenset({TODAS}) | DIGITOS_VALIDOS


@dataclass
class SaldoAgg:
    saldo_anterior: Decimal = Decimal("0")
    debitos: Decimal = Decimal("0")
    creditos: Decimal = Decimal("0")
    saldo_final: Decimal = Decimal("0")

    def es_cero(self) -> bool:
        return (
            self.saldo_anterior == 0
            and self.debitos == 0
            and self.creditos == 0
            and self.saldo_final == 0
        )

    def __iadd__(self, other: SaldoAgg) -> SaldoAgg:
        self.saldo_anterior += other.saldo_anterior
        self.debitos += other.debitos
        self.creditos += other.creditos
        self.saldo_final += other.saldo_final
        return self


@dataclass(frozen=True)
class BalancePruebaParams:
    periodo_inicial_anio: int
    periodo_inicial_mes: int
    periodo_final_anio: int
    periodo_final_mes: int
    presentacion: str
    presentacion_nivel: int | None
    clase: str
    saldos_terceros: bool
    mostrar_saldos_cero: bool


@dataclass
class FilaBalance:
    cuenta: str
    nombre_cuenta: str
    indent: int
    es_tercero: bool = False
    nit: int | None = None
    nit_descripcion: str = ""
    saldo_anterior: Decimal = Decimal("0")
    debitos: Decimal = Decimal("0")
    creditos: Decimal = Decimal("0")
    saldo_final: Decimal = Decimal("0")
    hijos: list[FilaBalance] = field(default_factory=list)


class BalancePruebaService:
    """Balance de prueba por rango de periodos."""

    @staticmethod
    def _validate_permission(user) -> None:
        if not user or not user.is_authenticated:
            raise BalancePruebaPermissionError()
        if not user.has_perm("contabilidad.view_plandecuentas"):
            raise BalancePruebaPermissionError()

    @classmethod
    def _parse_periodo(cls, qp, prefix: str) -> tuple[int, int]:
        anio_key = f"{prefix}[anio]"
        mes_key = f"{prefix}[mes]"
        raw_anio = qp.get(anio_key)
        if raw_anio in (None, ""):
            raise BalancePruebaDatoRequeridoError(f"{prefix}.anio")
        raw_mes = qp.get(mes_key)
        if raw_mes in (None, ""):
            raise BalancePruebaDatoRequeridoError(f"{prefix}.mes")
        try:
            anio = int(raw_anio)
            mes = int(raw_mes)
        except (TypeError, ValueError) as exc:
            raise BalancePruebaDatosInvalidosError(
                f"El periodo {prefix.replace('_', ' ')} debe tener año y mes numéricos.",
                field=prefix,
            ) from exc
        if mes < 1 or mes > 13:
            raise BalancePruebaDatosInvalidosError(
                f"El mes del {prefix.replace('_', ' ')} no es válido.",
                field=f"{prefix}.mes",
            )
        return anio, mes

    @staticmethod
    def _parse_presentacion(raw: str) -> tuple[str, int | None]:
        valor = (raw or "").strip().upper()
        if not valor:
            raise BalancePruebaDatoRequeridoError("presentacion")
        if valor in PresentacionBalancePrueba.BASICAS:
            return valor, None
        if (
            len(valor) == 2
            and valor[0] == PresentacionBalancePrueba.NIVEL
            and valor[1] in "123456"
        ):
            nivel = int(valor[1])
            return PresentacionBalancePrueba.NIVEL, nivel
        raise BalancePruebaDatosInvalidosError(
            "La presentación no es válida. Use T, M, D o N1..N6.",
            field="presentacion",
        )

    @classmethod
    def _parse_params(cls, qp) -> BalancePruebaParams:
        ini_anio, ini_mes = cls._parse_periodo(qp, "periodo_inicial")
        fin_anio, fin_mes = cls._parse_periodo(qp, "periodo_final")
        if (ini_anio, ini_mes) > (fin_anio, fin_mes):
            raise BalancePruebaDatosInvalidosError(
                "El periodo inicial no puede ser posterior al periodo final.",
                field="periodo_inicial",
            )

        presentacion, nivel = cls._parse_presentacion(qp.get("presentacion") or "")
        clase = (qp.get("clase") or ClaseBalancePrueba.TODAS).strip().upper()
        if clase not in ClaseBalancePrueba.VALIDAS:
            raise BalancePruebaDatosInvalidosError(
                "La clase debe ser T o un dígito del 1 al 9.",
                field="clase",
            )

        saldos_terceros = bool(parse_bool_param(qp, "saldos_terceros", default=False))
        mostrar_saldos_cero = bool(
            parse_bool_param(qp, "mostrar_saldos_cero", default=False)
        )
        if presentacion == PresentacionBalancePrueba.MAYORES:
            saldos_terceros = False

        return BalancePruebaParams(
            periodo_inicial_anio=ini_anio,
            periodo_inicial_mes=ini_mes,
            periodo_final_anio=fin_anio,
            periodo_final_mes=fin_mes,
            presentacion=presentacion,
            presentacion_nivel=nivel,
            clase=clase,
            saldos_terceros=saldos_terceros,
            mostrar_saldos_cero=mostrar_saldos_cero,
        )

    @staticmethod
    def _validar_periodos(params: BalancePruebaParams) -> None:
        if (
            obtener_periodo(params.periodo_inicial_anio, params.periodo_inicial_mes)
            is None
        ):
            raise PeriodoNotFoundError()
        if obtener_periodo(params.periodo_final_anio, params.periodo_final_mes) is None:
            raise PeriodoNotFoundError()

    @staticmethod
    def nivel_cuenta(codigo: str) -> int:
        return nivel_cuenta_puc(codigo)

    @staticmethod
    def _filtro_rango_periodo(params: BalancePruebaParams) -> Q:
        return filtro_rango_periodos(
            params.periodo_inicial_anio,
            params.periodo_inicial_mes,
            params.periodo_final_anio,
            params.periodo_final_mes,
        )

    @staticmethod
    def _filtro_documento_antes_periodo(anio: int, mes: int) -> Q:
        return Q(documento__anio__lt=anio) | (
            Q(documento__anio=anio) & Q(documento__mes__lt=mes)
        )

    @staticmethod
    def _filtro_documento_hasta_periodo(anio: int, mes: int) -> Q:
        return Q(documento__anio__lt=anio) | (
            Q(documento__anio=anio) & Q(documento__mes__lte=mes)
        )

    @classmethod
    def _filtro_rango_periodo_documento(cls, params: BalancePruebaParams) -> Q:
        return filtro_rango_periodos(
            params.periodo_inicial_anio,
            params.periodo_inicial_mes,
            params.periodo_final_anio,
            params.periodo_final_mes,
            campo_anio="documento__anio",
            campo_mes="documento__mes",
        )

    @classmethod
    def _agrupar_debitos_creditos(cls, qs, *group_fields: str):
        return qs.values(*group_fields).annotate(
            debitos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.DEBITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DC_FIELD,
                    )
                ),
                Decimal("0"),
            ),
            creditos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.CREDITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DC_FIELD,
                    )
                ),
                Decimal("0"),
            ),
        )

    @classmethod
    def _agregar_saldos(
        cls, params: BalancePruebaParams
    ) -> dict[tuple[int, int | None], SaldoAgg]:
        """Agrega saldos por (cuenta_id, tercero_id) desde movimientos vigentes."""
        agg: dict[tuple[int, int | None], SaldoAgg] = {}

        def _get(key: tuple[int, int | None]) -> SaldoAgg:
            if key not in agg:
                agg[key] = SaldoAgg()
            return agg[key]

        def _acumular(
            cid: int,
            tid: int | None,
            deb: Decimal,
            cred: Decimal,
            *,
            en_anterior: bool = False,
            en_movimiento: bool = False,
            en_final: bool = False,
        ) -> None:
            deb = deb or Decimal("0")
            cred = cred or Decimal("0")
            total = _get((cid, None))
            if en_anterior:
                total.saldo_anterior += deb - cred
            if en_movimiento:
                total.debitos += deb
                total.creditos += cred
            if en_final:
                total.saldo_final += deb - cred
            if tid is None:
                return
            tercero = _get((cid, tid))
            if en_anterior:
                tercero.saldo_anterior += deb - cred
            if en_movimiento:
                tercero.debitos += deb
                tercero.creditos += cred
            if en_final:
                tercero.saldo_final += deb - cred

        vigente = filtro_q_movimientos_vigentes()
        base_qs = DocumentoCtItem.objects.filter(vigente)

        antes_qs = base_qs.filter(
            cls._filtro_documento_antes_periodo(
                params.periodo_inicial_anio,
                params.periodo_inicial_mes,
            )
        )
        for row in cls._agrupar_debitos_creditos(
            antes_qs, "cuenta_contable_id", "tercero_id"
        ):
            _acumular(
                row["cuenta_contable_id"],
                row["tercero_id"],
                row["debitos"],
                row["creditos"],
                en_anterior=True,
            )

        mov_qs = base_qs.filter(cls._filtro_rango_periodo_documento(params))
        for row in cls._agrupar_debitos_creditos(
            mov_qs, "cuenta_contable_id", "tercero_id"
        ):
            _acumular(
                row["cuenta_contable_id"],
                row["tercero_id"],
                row["debitos"],
                row["creditos"],
                en_movimiento=True,
            )

        fin_qs = base_qs.filter(
            cls._filtro_documento_hasta_periodo(
                params.periodo_final_anio,
                params.periodo_final_mes,
            )
        )
        for row in cls._agrupar_debitos_creditos(
            fin_qs, "cuenta_contable_id", "tercero_id"
        ):
            _acumular(
                row["cuenta_contable_id"],
                row["tercero_id"],
                row["debitos"],
                row["creditos"],
                en_final=True,
            )

        return agg

    @staticmethod
    def _pasa_clase(cuenta: PlanDeCuentas, clase: str) -> bool:
        if clase == ClaseBalancePrueba.TODAS:
            return True
        return cuenta.cuenta_contable.startswith(clase)

    @classmethod
    def _cuenta_visible(
        cls, cuenta: PlanDeCuentas, params: BalancePruebaParams
    ) -> bool:
        if not cls._pasa_clase(cuenta, params.clase):
            return False
        if params.presentacion == PresentacionBalancePrueba.MAYORES:
            return cuenta.tipo_cuenta == TipoCuentaChoices.MAYOR
        if params.presentacion == PresentacionBalancePrueba.DETALLE:
            return cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE
        if (
            params.presentacion == PresentacionBalancePrueba.NIVEL
            and params.presentacion_nivel is not None
        ):
            return cuenta_visible_nivel(
                cuenta.cuenta_contable, params.presentacion_nivel
            )
        return True

    @staticmethod
    def _nit_valor(tercero) -> int | None:
        if tercero is None:
            return None
        digits = "".join(ch for ch in str(tercero.identificacion or "") if ch.isdigit())
        if not digits:
            return None
        try:
            return int(digits)
        except ValueError:
            return None

    @classmethod
    def _rollup_cuentas(
        cls,
        cuentas: list[PlanDeCuentas],
        agg: dict[tuple[int, int | None], SaldoAgg],
    ) -> dict[int, SaldoAgg]:
        por_cuenta: dict[int, SaldoAgg] = {}
        for cuenta in cuentas:
            por_cuenta[cuenta.id] = SaldoAgg()
            if cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
                directo = agg.get((cuenta.id, None))
                if directo:
                    por_cuenta[cuenta.id] += directo

        ordenadas = sorted(cuentas, key=lambda c: len(c.cuenta_contable), reverse=True)
        for cuenta in ordenadas:
            padre_id = cuenta.cuenta_padre_id
            if padre_id is None:
                continue
            if padre_id not in por_cuenta:
                por_cuenta[padre_id] = SaldoAgg()
            por_cuenta[padre_id] += por_cuenta[cuenta.id]

        return por_cuenta

    @classmethod
    def _construir_filas(
        cls,
        params: BalancePruebaParams,
        agg: dict[tuple[int, int | None], SaldoAgg],
    ) -> tuple[list[FilaBalance], dict[str, Decimal]]:
        cuentas_qs = PlanDeCuentas.objects.order_by("cuenta_contable")
        if params.clase != ClaseBalancePrueba.TODAS:
            cuentas_qs = cuentas_qs.filter(cuenta_contable__startswith=params.clase)
        cuentas = list(cuentas_qs)
        cuenta_ids_agg = {cid for (cid, _) in agg.keys()}
        existentes = {c.id for c in cuentas}
        faltantes = cuenta_ids_agg - existentes
        if faltantes:
            cuentas.extend(PlanDeCuentas.objects.filter(id__in=faltantes))
            cuentas.sort(key=lambda c: c.cuenta_contable)
        por_cuenta = cls._rollup_cuentas(cuentas, agg)
        hijos_map: dict[int | None, list[PlanDeCuentas]] = {}
        cuenta_by_id = {c.id: c for c in cuentas}
        visible_ids = {c.id for c in cuentas if cls._cuenta_visible(c, params)}

        def _padre_visible(cuenta: PlanDeCuentas) -> int | None:
            pid = cuenta.cuenta_padre_id
            while pid is not None and pid not in visible_ids:
                padre = cuenta_by_id.get(pid)
                if padre is None:
                    break
                pid = padre.cuenta_padre_id
            return pid

        for cuenta in cuentas:
            if cuenta.id not in visible_ids:
                continue
            hijos_map.setdefault(_padre_visible(cuenta), []).append(cuenta)

        terceros_por_cuenta: dict[int, list[tuple[int | None, SaldoAgg]]] = {}
        if params.saldos_terceros:
            for (cid, tid), saldo in agg.items():
                if tid is None:
                    continue
                cuenta = cuenta_by_id.get(cid)
                if cuenta is None or not cuenta.requiere_nit:
                    continue
                terceros_por_cuenta.setdefault(cid, []).append((tid, saldo))

        def _fila_desde_agg(
            cuenta: PlanDeCuentas,
            saldo: SaldoAgg,
            indent: int,
            *,
            es_tercero: bool = False,
            nit=None,
            nit_desc: str = "",
        ) -> FilaBalance | None:
            if not params.mostrar_saldos_cero and saldo.es_cero():
                return None
            return FilaBalance(
                cuenta=cuenta.cuenta_contable,
                nombre_cuenta=cuenta.descripcion if not es_tercero else nit_desc,
                indent=indent,
                es_tercero=es_tercero,
                nit=nit,
                nit_descripcion=nit_desc,
                saldo_anterior=saldo.saldo_anterior,
                debitos=saldo.debitos,
                creditos=saldo.creditos,
                saldo_final=saldo.saldo_final,
            )

        def _build_tree(padre_id: int | None, depth: int) -> list[FilaBalance]:
            filas: list[FilaBalance] = []
            for cuenta in hijos_map.get(padre_id, []):
                saldo = por_cuenta.get(cuenta.id, SaldoAgg())
                fila = _fila_desde_agg(cuenta, saldo, depth)
                if fila is None and not terceros_por_cuenta.get(cuenta.id):
                    continue
                if fila is None:
                    fila = FilaBalance(
                        cuenta=cuenta.cuenta_contable,
                        nombre_cuenta=cuenta.descripcion,
                        indent=depth,
                    )

                fila.hijos = _build_tree(cuenta.id, depth + 1)

                if params.saldos_terceros and cuenta.requiere_nit:
                    from ewoa.common.models.tercero import Tercero

                    tercero_ids = [
                        tid for tid, _ in terceros_por_cuenta.get(cuenta.id, [])
                    ]
                    terceros = {
                        t.id: t for t in Tercero.objects.filter(pk__in=tercero_ids)
                    }
                    for tid, saldo_tercero in sorted(
                        terceros_por_cuenta.get(cuenta.id, []),
                        key=lambda x: (
                            terceros.get(x[0]).identificacion
                            if terceros.get(x[0])
                            else ""
                        ),
                    ):
                        tercero = terceros.get(tid)
                        nit_desc = (
                            (tercero.descripcion or "").strip() if tercero else ""
                        )
                        sub = _fila_desde_agg(
                            cuenta,
                            saldo_tercero,
                            depth + 1,
                            es_tercero=True,
                            nit=cls._nit_valor(tercero),
                            nit_desc=nit_desc,
                        )
                        if sub:
                            fila.hijos.append(sub)

                if (
                    not params.mostrar_saldos_cero
                    and saldo.es_cero()
                    and not fila.hijos
                ):
                    continue
                filas.append(fila)
            return filas

        raices = _build_tree(None, 0)
        totales = cls._calcular_totales(raices)
        return raices, totales

    @staticmethod
    def _calcular_totales(filas: list[FilaBalance]) -> dict[str, Decimal]:
        tot = SaldoAgg()
        for fila in filas:
            if fila.es_tercero:
                continue
            tot += SaldoAgg(
                saldo_anterior=fila.saldo_anterior,
                debitos=fila.debitos,
                creditos=fila.creditos,
                saldo_final=fila.saldo_final,
            )
        diferencia = tot.debitos - tot.creditos
        resultado = {
            "saldo_anterior": tot.saldo_anterior,
            "debitos": tot.debitos,
            "creditos": tot.creditos,
            "saldo_final": tot.saldo_final,
            "diferencia_debitos_creditos": Decimal("0"),
        }
        if diferencia != 0:
            resultado["diferencia_debitos_creditos"] = diferencia
        return resultado

    @classmethod
    def _saldo_clase_raiz(
        cls,
        cuentas: list[PlanDeCuentas],
        por_cuenta: dict[int, SaldoAgg],
        codigo: str,
    ) -> Decimal:
        cuenta = next(
            (
                c
                for c in cuentas
                if c.cuenta_contable == codigo and c.cuenta_padre_id is None
            ),
            None,
        )
        if cuenta is None:
            return Decimal("0")
        return por_cuenta.get(cuenta.id, SaldoAgg()).saldo_final

    @classmethod
    def _calcular_verificacion_patrimonial(
        cls, agg: dict[tuple[int, int | None], SaldoAgg]
    ) -> dict[str, Any]:
        """Activo − Pasivo vs Patrimonio + utilidad (clases 4–7) con saldos finales."""
        cuentas = list(PlanDeCuentas.objects.order_by("cuenta_contable"))
        por_cuenta = cls._rollup_cuentas(cuentas, agg)

        saldo_activo = cls._saldo_clase_raiz(cuentas, por_cuenta, "1")
        saldo_pasivo = cls._saldo_clase_raiz(cuentas, por_cuenta, "2")
        saldo_patrimonio = cls._saldo_clase_raiz(cuentas, por_cuenta, "3")
        saldo_ingresos = cls._saldo_clase_raiz(cuentas, por_cuenta, "4")
        saldo_gastos = cls._saldo_clase_raiz(cuentas, por_cuenta, "5")
        saldo_costos_venta = cls._saldo_clase_raiz(cuentas, por_cuenta, "6")
        saldo_costos_prod = cls._saldo_clase_raiz(cuentas, por_cuenta, "7")

        utilidad = (
            -saldo_ingresos - saldo_gastos - saldo_costos_venta - saldo_costos_prod
        )
        verificacion_activo_menos_pasivo = saldo_activo + saldo_pasivo
        patrimonio_mas_utilidad = (-saldo_patrimonio) + utilidad
        diferencia = verificacion_activo_menos_pasivo - patrimonio_mas_utilidad
        cuadrado = abs(diferencia) < Decimal("0.005")

        return {
            "activo": abs(saldo_activo),
            "pasivo": abs(saldo_pasivo),
            "patrimonio": abs(saldo_patrimonio),
            "utilidad": utilidad,
            "verificacion_activo_menos_pasivo": verificacion_activo_menos_pasivo,
            "patrimonio_mas_utilidad": patrimonio_mas_utilidad,
            "diferencia": Decimal("0") if cuadrado else diferencia,
            "cuadrado": cuadrado,
            "estado": "CUADRADO" if cuadrado else "DESCUADRADO",
        }

    @classmethod
    def _calcular_verificacion_libros(
        cls, params: BalancePruebaParams
    ) -> dict[str, Any]:
        """Cuadre de débitos/créditos y documentos descuadrados en el rango consultado."""
        vigente = filtro_q_movimientos_vigentes()
        mov_qs = DocumentoCtItem.objects.filter(vigente).filter(
            cls._filtro_rango_periodo_documento(params)
        )
        totales_mov = mov_qs.aggregate(
            debitos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.DEBITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DC_FIELD,
                    )
                ),
                Decimal("0"),
            ),
            creditos=Coalesce(
                Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.CREDITO,
                            then=F("valor_movimiento"),
                        ),
                        default=_ZERO,
                        output_field=_DC_FIELD,
                    )
                ),
                Decimal("0"),
            ),
        )
        diferencia = totales_mov["debitos"] - totales_mov["creditos"]

        rango_docs = filtro_rango_periodos(
            params.periodo_inicial_anio,
            params.periodo_inicial_mes,
            params.periodo_final_anio,
            params.periodo_final_mes,
            campo_anio="documento__anio",
            campo_mes="documento__mes",
        )
        docs_agg = (
            DocumentoCtItem.objects.filter(documento__anulado=False)
            .filter(rango_docs)
            .values("documento_id")
            .annotate(
                total_debitos=Coalesce(
                    Sum(
                        Case(
                            When(
                                debito_credito=DebitoCreditoChoices.DEBITO,
                                then=F("valor_movimiento"),
                            ),
                            default=_ZERO,
                            output_field=_DC_FIELD,
                        )
                    ),
                    Decimal("0"),
                ),
                total_creditos=Coalesce(
                    Sum(
                        Case(
                            When(
                                debito_credito=DebitoCreditoChoices.CREDITO,
                                then=F("valor_movimiento"),
                            ),
                            default=_ZERO,
                            output_field=_DC_FIELD,
                        )
                    ),
                    Decimal("0"),
                ),
            )
        )
        cantidad_documentos_descuadrados = sum(
            1
            for row in docs_agg
            if row["total_debitos"] != row["total_creditos"]
            and not (row["total_debitos"] == 0 and row["total_creditos"] == 0)
        )

        cuadrado = (
            abs(diferencia) < Decimal("0.005") and cantidad_documentos_descuadrados == 0
        )
        return {
            "diferencia_debitos_creditos": (
                Decimal("0") if abs(diferencia) < Decimal("0.005") else diferencia
            ),
            "cantidad_documentos_descuadrados": cantidad_documentos_descuadrados,
            "cuadrado": cuadrado,
            "estado": "CUADRADO" if cuadrado else "DESCUADRADO",
        }

    @staticmethod
    def _serializar_verificacion_patrimonial(
        verificacion: dict[str, Any],
    ) -> dict[str, Any]:
        libros = verificacion["libros"]
        return {
            "activo": float(verificacion["activo"]),
            "pasivo": float(verificacion["pasivo"]),
            "patrimonio": float(verificacion["patrimonio"]),
            "utilidad": float(verificacion["utilidad"]),
            "verificacion_activo_menos_pasivo": float(
                verificacion["verificacion_activo_menos_pasivo"]
            ),
            "patrimonio_mas_utilidad": float(verificacion["patrimonio_mas_utilidad"]),
            "diferencia": float(verificacion["diferencia"]),
            "cuadrado": verificacion["cuadrado"],
            "estado": verificacion["estado"],
            "libros": {
                "diferencia_debitos_creditos": float(
                    libros["diferencia_debitos_creditos"]
                ),
                "cantidad_documentos_descuadrados": libros[
                    "cantidad_documentos_descuadrados"
                ],
                "cuadrado": libros["cuadrado"],
                "estado": libros["estado"],
            },
        }

    @classmethod
    def _serializar_fila(cls, fila: FilaBalance) -> dict[str, Any]:
        return {
            "cuenta": fila.cuenta,
            "nombre_cuenta": fila.nombre_cuenta,
            "indent": fila.indent,
            "es_tercero": fila.es_tercero,
            "nit": fila.nit,
            "nit_descripcion": fila.nit_descripcion,
            "saldo_anterior": float(fila.saldo_anterior),
            "debitos": float(fila.debitos),
            "creditos": float(fila.creditos),
            "saldo_final": float(fila.saldo_final),
            "hijos": [cls._serializar_fila(h) for h in fila.hijos],
        }

    @classmethod
    def _periodo_texto(cls, anio: int, mes: int) -> str:
        return f"{anio}-{mes:02d}"

    @classmethod
    def calcular_datos(cls, params: BalancePruebaParams) -> dict[str, Any]:
        agg = cls._agregar_saldos(params)
        filas, totales = cls._construir_filas(params, agg)
        verificacion_patrimonial = cls._calcular_verificacion_patrimonial(agg)
        verificacion_patrimonial["libros"] = cls._calcular_verificacion_libros(params)
        return {
            "periodo_desde": cls._periodo_texto(
                params.periodo_inicial_anio, params.periodo_inicial_mes
            ),
            "periodo_hasta": cls._periodo_texto(
                params.periodo_final_anio, params.periodo_final_mes
            ),
            "presentacion": params.presentacion
            + (str(params.presentacion_nivel) if params.presentacion_nivel else ""),
            "clase": params.clase,
            "saldos_terceros": params.saldos_terceros,
            "filas": filas,
            "totales": totales,
            "verificacion_patrimonial": verificacion_patrimonial,
        }

    @classmethod
    def consultar(cls, user, query_params) -> dict[str, Any]:
        cls._validate_permission(user)
        params = cls._parse_params(query_params)
        cls._validar_periodos(params)
        datos = cls.calcular_datos(params)
        return {
            "message": "Balance de prueba",
            "data": {
                "periodo_desde": datos["periodo_desde"],
                "periodo_hasta": datos["periodo_hasta"],
                "presentacion": datos["presentacion"],
                "clase": datos["clase"],
                "saldos_terceros": datos["saldos_terceros"],
                "filas": [cls._serializar_fila(f) for f in datos["filas"]],
                "totales": {k: float(v) for k, v in datos["totales"].items()},
                "verificacion_patrimonial": cls._serializar_verificacion_patrimonial(
                    datos["verificacion_patrimonial"]
                ),
            },
        }

    @classmethod
    def _aplanar_filas(cls, filas: list[FilaBalance]) -> list[FilaBalance]:
        resultado: list[FilaBalance] = []

        def _walk(nodos: list[FilaBalance]) -> None:
            for nodo in nodos:
                resultado.append(nodo)
                _walk(nodo.hijos)

        _walk(filas)
        return resultado

    @classmethod
    def build_report_context(cls, request) -> dict[str, Any]:
        cls._validate_permission(request.user)
        params = cls._parse_params(request.query_params)
        cls._validar_periodos(params)
        datos = cls.calcular_datos(params)
        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "titulo_informe": "Balance de prueba",
            "filtros": {
                "periodo_desde": datos["periodo_desde"],
                "periodo_hasta": datos["periodo_hasta"],
                "presentacion": datos["presentacion"],
                "clase": datos["clase"],
                "saldos_terceros": datos["saldos_terceros"],
            },
            "filas": cls._aplanar_filas(datos["filas"]),
            "totales": datos["totales"],
            "verificacion_patrimonial": datos["verificacion_patrimonial"],
            "sin_datos": len(datos["filas"]) == 0,
        }

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        ctx = cls.build_report_context(request)
        html = render_to_string("pdf_templates/balance_prueba.html", ctx)
        try:
            pdf_bytes = HTML(string=html).write_pdf()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Error al generar PDF balance de prueba")
            raise BalancePruebaDatosInvalidosError(
                "Ocurrió un error al generar el PDF del balance de prueba.",
                field="imprimir",
            ) from exc
        buffer = BytesIO(pdf_bytes)
        filename = (
            f"balance_prueba_{ctx['filtros']['periodo_desde']}_"
            f"{ctx['filtros']['periodo_hasta']}.pdf"
        )
        return FileResponse(buffer, as_attachment=True, filename=filename)
