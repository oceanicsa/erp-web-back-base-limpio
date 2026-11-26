"""Informe comparativo cuentas en rango de períodos.

Columnas mensuales entre ``mes_inicial`` y ``mes_final`` con modos:

- **CT**: solo cuentas del PUC.
- **CC**: solo centros de costo con movimiento.
- **CT-CC**: matriz cuenta × centro de costo.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.utils.meses_utils import nombre_mes_corto
from ewoa.contabilidad.errors.errores_informe_comparativo import (
    ComparativoDatoRequeridoError,
    ComparativoDatosInvalidosError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.comparativo_constants import (
    ModoComparativoRango,
    ValorDeComparativo,
)
from ewoa.contabilidad.services.comparativo_contable_base import ComparativoContableBase
from ewoa.utils.request_parsers import parse_int_param


class ComparativoCuentasRangoPeriodosService(ComparativoContableBase):
    """Comparativo mensual en rango con presentación T/M/D/N y filtro de centros."""

    MODOS_VALIDOS = ModoComparativoRango.VALIDOS

    @classmethod
    def params_desde_query(cls, query_params) -> dict[str, Any]:
        """Parsea año, rango de meses, ``modo``, ``presentacion`` y filtros opcionales."""
        anio = parse_int_param(query_params, "anio")
        mes_inicial = parse_int_param(query_params, "mes_inicial")
        mes_final = parse_int_param(query_params, "mes_final")
        modo = (query_params.get("modo") or "").strip().upper()
        presentacion = (query_params.get("presentacion") or "").strip().upper()
        if anio is None:
            raise ComparativoDatoRequeridoError("anio")
        if mes_inicial is None:
            raise ComparativoDatoRequeridoError("mes_inicial")
        if mes_final is None:
            raise ComparativoDatoRequeridoError("mes_final")
        if not modo:
            raise ComparativoDatoRequeridoError("modo")
        if modo not in cls.MODOS_VALIDOS:
            raise ComparativoDatosInvalidosError(
                _("modo no es válido."),
                field="modo",
            )
        if not presentacion:
            raise ComparativoDatoRequeridoError("presentacion")
        if mes_inicial > mes_final:
            raise ComparativoDatosInvalidosError(
                "mes_inicial no puede ser mayor que mes_final.",
                field="mes_inicial",
            )

        centro_ids = cls.parse_int_list(query_params, "centro_costo")
        return {
            "anio": anio,
            "mes_inicial": mes_inicial,
            "mes_final": mes_final,
            "modo": modo,
            "presentacion": presentacion,
            "centro_ids": centro_ids,
            "valor_de": cls.valor_de_param(
                query_params, default=ValorDeComparativo.DEBITO_CREDITO
            ),
            "valores_en_miles": cls.valores_en_miles_param(query_params, default=False),
        }

    @classmethod
    def _meses_rango(cls, mes_ini: int, mes_fin: int) -> list[int]:
        """Lista de meses calendario inclusive entre ``mes_ini`` y ``mes_fin``."""
        return list(range(mes_ini, mes_fin + 1))

    @classmethod
    def _valores_informe_cuentas(
        cls,
        params: dict[str, Any],
        cuentas: list[PlanDeCuentas],
        meses: list[int],
        centro_ids: list[int] | None,
    ) -> dict[int, list[float]]:
        matriz = cls.matriz_valores_cuentas_meses(
            params["anio"],
            meses,
            cuentas,
            params["valor_de"],
            centro_ids=centro_ids or None,
        )
        en_miles = params["valores_en_miles"]
        return {
            cuenta_id: cls.floats_informe(vals, en_miles)
            for cuenta_id, vals in matriz.items()
        }

    @classmethod
    def _totales_arbol(cls, arbol: list[dict], columnas: int) -> list[float]:
        totales = [Decimal("0")] * columnas
        for nodo in arbol:
            for i, v in enumerate(nodo["valores"]):
                totales[i] += Decimal(str(v))
        return [float(v) for v in totales]

    @classmethod
    def _bloques_modo_ct(
        cls, params: dict[str, Any], cuentas: list[PlanDeCuentas]
    ) -> list[dict]:
        meses = cls._meses_rango(params["mes_inicial"], params["mes_final"])
        centro_ids = params["centro_ids"] or None
        if centro_ids:
            cls.validar_centros(centro_ids)
        valores = cls._valores_informe_cuentas(params, cuentas, meses, centro_ids)
        arbol = cls.construir_arbol_cuentas(cuentas, valores, columnas=len(meses))
        arbol = cls.filtrar_arbol_con_movimiento(arbol)
        if not arbol:
            return []
        return [
            {
                "tipo": "cuentas",
                "filas_arbol": arbol,
                "totales_meses": cls._totales_arbol(arbol, len(meses)),
            }
        ]

    @classmethod
    def _bloques_modo_cc(
        cls, params: dict[str, Any], cuentas: list[PlanDeCuentas]
    ) -> list[dict]:
        meses = cls._meses_rango(params["mes_inicial"], params["mes_final"])
        cuenta_ids = {c.id for c in cuentas}
        centro_ids = params["centro_ids"]
        if centro_ids:
            cls.validar_centros(centro_ids)
            centros = list(
                CentroDeCosto.objects.filter(id__in=centro_ids).order_by("descripcion")
            )
        else:
            ids_found = cls.centros_con_movimiento(params["anio"], meses, cuenta_ids)
            centros = list(
                CentroDeCosto.objects.filter(id__in=ids_found).order_by("descripcion")
            )

        bloques = []
        totales_general = [Decimal("0")] * len(meses)
        for centro in centros:
            valores = cls._valores_informe_cuentas(
                params, cuentas, meses, centro_ids=[centro.id]
            )
            arbol = cls.construir_arbol_cuentas(cuentas, valores, columnas=len(meses))
            arbol = cls.filtrar_arbol_con_movimiento(arbol)
            if not arbol:
                continue
            totales = [Decimal("0")] * len(meses)
            for nodo in arbol:
                for i, v in enumerate(nodo["valores"]):
                    totales[i] += Decimal(str(v))
                    totales_general[i] += Decimal(str(v))
            bloques.append(
                {
                    "tipo": "centro",
                    "centro": centro.descripcion,
                    "filas_arbol": arbol,
                    "totales_meses": [float(v) for v in totales],
                }
            )
        if not bloques:
            return []
        bloques.append(
            {
                "tipo": "total_general",
                "totales_meses": [float(v) for v in totales_general],
            }
        )
        return bloques

    @classmethod
    def _bloques_modo_ct_cc(
        cls, params: dict[str, Any], cuentas: list[PlanDeCuentas]
    ) -> list[dict]:
        meses = cls._meses_rango(params["mes_inicial"], params["mes_final"])
        centro_filtro = params["centro_ids"] or None
        if centro_filtro:
            cls.validar_centros(centro_filtro)
        filas = []
        for cuenta in cuentas:
            valores = cls._valores_informe_cuentas(
                params, [cuenta], meses, centro_filtro
            )[cuenta.id]
            nodo = {
                "cuenta": cuenta.cuenta_contable,
                "nombre_cuenta": cuenta.descripcion,
                "valores": valores,
                "hijos": [],
            }
            if cuenta.requiere_centro_costo:
                centro_ids = cls.centros_con_movimiento(
                    params["anio"],
                    meses,
                    {cuenta.id},
                    centro_filtro,
                )
                centros = {
                    c.id: c for c in CentroDeCosto.objects.filter(id__in=centro_ids)
                }
                for centro_id in centro_ids:
                    c_vals = cls._valores_informe_cuentas(
                        params, [cuenta], meses, centro_ids=[centro_id]
                    )[cuenta.id]
                    centro = centros.get(centro_id)
                    nodo["hijos"].append(
                        {
                            "cuenta": centro.descripcion if centro else str(centro_id),
                            "nombre_cuenta": "Centro de costo",
                            "valores": c_vals,
                            "hijos": [],
                        }
                    )
            filas.append(nodo)
        filas = cls.filtrar_arbol_con_movimiento(filas)
        if not filas:
            return []
        totales = [Decimal("0")] * len(meses)
        for nodo in filas:
            for i, v in enumerate(nodo["valores"]):
                totales[i] += Decimal(str(v))
        return [
            {
                "tipo": "cuentas_centros",
                "filas": filas,
                "totales_meses": [float(v) for v in totales],
            }
        ]

    @classmethod
    def calcular_datos(cls, user, params: dict[str, Any]) -> dict[str, Any]:
        """Valida períodos, filtra cuentas y delega en el bloque según ``modo``."""
        cls.validar_permiso(user)
        cls.validar_periodo(params["anio"], params["mes_inicial"])
        cls.validar_periodo(params["anio"], params["mes_final"])

        todas = list(PlanDeCuentas.objects.all().order_by("cuenta_contable"))
        cuentas = cls.cuentas_visibles(todas, params["presentacion"])

        if params["modo"] == ModoComparativoRango.CUENTA:
            bloques = cls._bloques_modo_ct(params, cuentas)
        elif params["modo"] == ModoComparativoRango.CENTRO_COSTO:
            bloques = cls._bloques_modo_cc(params, cuentas)
        else:
            bloques = cls._bloques_modo_ct_cc(params, cuentas)

        meses = cls._meses_rango(params["mes_inicial"], params["mes_final"])
        return {
            "anio": params["anio"],
            "mes_inicial": params["mes_inicial"],
            "mes_final": params["mes_final"],
            "modo": params["modo"],
            "presentacion": params["presentacion"],
            "valor_de": params["valor_de"],
            "valores_en_miles": params["valores_en_miles"],
            "meses": [nombre_mes_corto(m) for m in meses],
            "bloques": bloques,
            "fecha_generacion": timezone.now().isoformat(),
        }

    @classmethod
    def build_report_context(cls, user, query_params, request=None) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        p = params
        centros_txt = "Todos" if not p["centro_ids"] else str(len(p["centro_ids"]))
        return {
            "titulo_informe": "Comparativo cuentas rango períodos",
            **data,
            **cls.empresa_context(request),
            "subtitulo_informe": (
                f"{p['anio']} · meses {p['mes_inicial']:02d}–{p['mes_final']:02d}"
            ),
            "filtros_filas": [
                (
                    "Modo",
                    p["modo"],
                    "Presentación",
                    p["presentacion"],
                ),
                (
                    "Valor de",
                    p["valor_de"],
                    "Valores en miles",
                    "Sí" if p["valores_en_miles"] else "No",
                ),
                ("Centros de costo", centros_txt, "", ""),
            ],
            "sin_datos": not any(
                b.get("filas_arbol") or b.get("filas") for b in data["bloques"]
            ),
            "fecha_generacion": datetime.now(),
            "params": params,
        }

    @classmethod
    def generar_json(cls, user, query_params) -> dict[str, Any]:
        data = cls.calcular_datos(user, cls.params_desde_query(query_params))
        return {
            "message": "Comparativo cuentas rango períodos generado exitosamente",
            "data": data,
        }

    @classmethod
    def generar_pdf(cls, user, query_params, request=None):
        ctx = cls.build_report_context(user, query_params, request=request)
        html = render_to_string(
            "pdf_templates/comparativo_cuentas_rango_periodos.html", ctx
        )
        p = ctx["params"]
        nombre = (
            f"comparativo_rango_{p['modo']}_{p['anio']}"
            f"{p['mes_inicial']:02d}_{p['mes_final']:02d}.pdf"
        )
        return cls.generar_pdf_response(html, nombre, request=request)

    @classmethod
    def generar_excel(cls, user, query_params, request=None):
        from ewoa.contabilidad.services.comparativo_rango_periodos_excel_service import (
            ComparativoRangoPeriodosExcelService,
        )

        ctx = cls.build_report_context(user, query_params, request=request)
        return ComparativoRangoPeriodosExcelService.export_excel(ctx)
