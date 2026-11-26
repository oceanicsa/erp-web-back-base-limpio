"""Informe comparativo cuenta entre dos períodos.

Compara saldos o movimiento (``valor_de``) de un conjunto de cuentas entre
``periodo_1`` y ``periodo_2``, con diferencia y variación porcentual.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from django.template.loader import render_to_string
from django.utils import timezone

from ewoa.contabilidad.errors.errores_informe_comparativo import (
    ComparativoDatoRequeridoError,
    ComparativoDatosInvalidosError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.comparativo_constants import (
    PresentacionComparativo,
    ValorDeComparativo,
)
from ewoa.contabilidad.services.comparativo_contable_base import ComparativoContableBase
from ewoa.contabilidad.utils.puc_cuenta import (
    expandir_cuentas_arbol,
    ids_detalle_para_saldos,
)


class ComparativoCuentaPeriodoService(ComparativoContableBase):
    """Comparativo de dos puntos en el tiempo sobre las mismas cuentas."""

    @classmethod
    def params_desde_query(cls, query_params) -> dict[str, Any]:
        """Lee ``periodo_1``, ``periodo_2``, ``cuenta_contable`` y ``valor_de``."""
        try:
            anio1, mes1 = cls.parse_periodo_punto(query_params, "periodo_1")
            anio2, mes2 = cls.parse_periodo_punto(query_params, "periodo_2")
        except ComparativoDatosInvalidosError:
            raise
        except Exception as exc:
            raise ComparativoDatoRequeridoError("periodo_1") from exc

        cuenta_ids = cls.parse_int_list(query_params, "cuenta_contable")
        if not cuenta_ids:
            raise ComparativoDatoRequeridoError("cuenta_contable")
        valor_de = cls.valor_de_param(
            query_params, default=ValorDeComparativo.DEBITO_CREDITO
        )
        return {
            "periodo_1": (anio1, mes1),
            "periodo_2": (anio2, mes2),
            "cuenta_ids": cuenta_ids,
            "valor_de": valor_de,
            "presentacion": PresentacionComparativo.TODAS,
        }

    @classmethod
    def calcular_datos(cls, user, params: dict[str, Any]) -> dict[str, Any]:
        """Calcula valores por cuenta, árbol PUC y filas planas con diferencia y %."""
        cls.validar_permiso(user)
        anio1, mes1 = params["periodo_1"]
        anio2, mes2 = params["periodo_2"]
        cls.validar_periodo(anio1, mes1)
        cls.validar_periodo(anio2, mes2)
        cuentas_sel = cls.validar_cuentas(params["cuenta_ids"])
        cuentas_arbol = expandir_cuentas_arbol(params["cuenta_ids"])
        ids_saldo = ids_detalle_para_saldos(params["cuenta_ids"])

        agg1 = cls.consolidar_por_cuenta(
            cls.agregar_saldos_periodo(anio1, mes1, ids_saldo)
        )
        agg2 = cls.consolidar_por_cuenta(
            cls.agregar_saldos_periodo(anio2, mes2, ids_saldo)
        )

        valores: dict[int, list[Decimal]] = {}
        filas_planas = []
        for cuenta in cuentas_sel:
            v1 = cls.valor_cuenta_desde_agg(cuenta, agg1, params["valor_de"])
            v2 = cls.valor_cuenta_desde_agg(cuenta, agg2, params["valor_de"])
            diff = v1 - v2
            pct = cls.porcentaje_variacion(v1, v2)
            pct_informe = pct if pct is not None else Decimal("0")
            valores[cuenta.id] = [v1, v2, diff, pct_informe]
            filas_planas.append(
                {
                    "cuenta": cuenta.cuenta_contable,
                    "nombre_cuenta": cuenta.descripcion,
                    "periodo_1": float(v1),
                    "periodo_2": float(v2),
                    "diferencia": float(diff),
                    "porcentaje": float(pct_informe),
                }
            )

        filas_planas = [
            f
            for f in filas_planas
            if f["periodo_1"] != 0 or f["periodo_2"] != 0 or f["diferencia"] != 0
        ]

        for cuenta in cuentas_arbol:
            if cuenta.id in valores:
                continue
            v1 = cls.valor_cuenta_desde_agg(cuenta, agg1, params["valor_de"])
            v2 = cls.valor_cuenta_desde_agg(cuenta, agg2, params["valor_de"])
            diff = v1 - v2
            pct = cls.porcentaje_variacion(v1, v2)
            pct_informe = pct if pct is not None else Decimal("0")
            valores[cuenta.id] = [v1, v2, diff, pct_informe]

        arbol = cls.construir_arbol_cuentas(cuentas_arbol, valores, columnas=4)
        arbol = cls.filtrar_arbol_con_movimiento(arbol)
        return {
            "periodo_1": {"anio": anio1, "mes": mes1},
            "periodo_2": {"anio": anio2, "mes": mes2},
            "valor_de": params["valor_de"],
            "filas_planas": filas_planas,
            "filas_arbol": arbol,
            "fecha_generacion": timezone.now().isoformat(),
        }

    @classmethod
    def build_report_context(cls, user, query_params, request=None) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        p1 = data["periodo_1"]
        p2 = data["periodo_2"]
        etq1 = f"{p1['mes']:02d}/{p1['anio']}"
        etq2 = f"{p2['mes']:02d}/{p2['anio']}"
        cuentas_txt = str(len(params["cuenta_ids"]))
        return {
            "titulo_informe": "Comparativo cuenta período",
            **data,
            **cls.empresa_context(request),
            "subtitulo_informe": f"{etq1} vs {etq2}",
            "filtros_filas": [
                ("Período 1", etq1, "Período 2", etq2),
                ("Valor de", params["valor_de"], "Cuentas", cuentas_txt),
            ],
            "sin_datos": len(data["filas_planas"]) == 0
            and len(data["filas_arbol"]) == 0,
            "etiqueta_periodo_1": etq1,
            "etiqueta_periodo_2": etq2,
            "fecha_generacion": datetime.now(),
            "params": params,
        }

    @classmethod
    def generar_json(cls, user, query_params) -> dict[str, Any]:
        data = cls.calcular_datos(user, cls.params_desde_query(query_params))
        return {
            "message": "Comparativo cuenta período generado exitosamente",
            "data": data,
        }

    @classmethod
    def generar_pdf(cls, user, query_params, request=None):
        ctx = cls.build_report_context(user, query_params, request=request)
        html = render_to_string("pdf_templates/comparativo_cuenta_periodo.html", ctx)
        p1, p2 = ctx["params"]["periodo_1"], ctx["params"]["periodo_2"]
        nombre = f"comparativo_cuenta_periodo_{p1[0]}{p1[1]:02d}_{p2[0]}{p2[1]:02d}.pdf"
        return cls.generar_pdf_response(html, nombre, request=request)

    @classmethod
    def generar_excel(cls, user, query_params, request=None):
        from ewoa.contabilidad.services.comparativo_cuenta_periodo_excel_service import (
            ComparativoCuentaPeriodoExcelService,
        )

        ctx = cls.build_report_context(user, query_params, request=request)
        return ComparativoCuentaPeriodoExcelService.export_excel(ctx)
