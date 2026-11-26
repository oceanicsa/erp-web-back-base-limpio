"""Informe comparativo grupos de cuentas por período.

Suma dos grupos de cuentas mes a mes durante un año y muestra diferencia y
variación porcentual entre ambos totales.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from django.template.loader import render_to_string
from django.utils import timezone

from ewoa.common.utils.meses_utils import nombre_mes_largo
from ewoa.contabilidad.errors.errores_informe_comparativo import (
    ComparativoDatoRequeridoError,
    ComparativoDatosInvalidosError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.comparativo_constants import ValorDeComparativo
from ewoa.contabilidad.services.comparativo_contable_base import ComparativoContableBase
from ewoa.contabilidad.utils.puc_cuenta import ids_detalle_para_saldos


class ComparativoGruposCuentasService(ComparativoContableBase):
    """Comparativo anual de dos conjuntos de cuentas (grupo 1 vs grupo 2)."""

    @classmethod
    def params_desde_query(cls, query_params) -> dict[str, Any]:
        """Lee ``periodo``, ``cuentas_1``, ``cuentas_2`` y ``valor_de``."""
        try:
            anio, mes = cls.parse_periodo_punto(query_params, "periodo")
        except ComparativoDatosInvalidosError:
            raise
        except Exception as exc:
            raise ComparativoDatoRequeridoError("periodo") from exc

        cuentas_1 = cls.parse_int_list(query_params, "cuentas_1")
        cuentas_2 = cls.parse_int_list(query_params, "cuentas_2")
        if not cuentas_1:
            raise ComparativoDatoRequeridoError("cuentas_1")
        if not cuentas_2:
            raise ComparativoDatoRequeridoError("cuentas_2")

        solape = sorted(set(cuentas_1) & set(cuentas_2))
        if solape:
            raise ComparativoDatosInvalidosError(
                "No se puede usar la misma cuenta en Grupo 1 y Grupo 2.",
                field="cuentas_1",
            )

        valor_de = cls.valor_de_param(
            query_params, default=ValorDeComparativo.DEBITO_CREDITO
        )
        return {
            "periodo": (anio, mes),
            "cuentas_1": cuentas_1,
            "cuentas_2": cuentas_2,
            "valor_de": valor_de,
        }

    @classmethod
    def _etiqueta_grupo(
        cls, cuentas: list[PlanDeCuentas], *, max_visibles: int = 2
    ) -> str:
        """Etiqueta legible: códigos (y nombre si hay una sola) + “+N más”."""
        if not cuentas:
            return "—"
        ordenadas = sorted(cuentas, key=lambda c: c.cuenta_contable)
        if len(ordenadas) == 1:
            c = ordenadas[0]
            return f"{c.cuenta_contable} — {c.descripcion}"
        visibles = ordenadas[:max_visibles]
        texto = ", ".join(c.cuenta_contable for c in visibles)
        resto = len(ordenadas) - len(visibles)
        if resto > 0:
            texto = f"{texto} (+{resto} más)"
        return texto

    @classmethod
    def _meta_grupos(cls, params: dict[str, Any]) -> dict[str, Any]:
        cuentas_1 = cls.validar_cuentas(params["cuentas_1"])
        cuentas_2 = cls.validar_cuentas(params["cuentas_2"])
        return {
            "grupo_1": {
                "etiqueta": cls._etiqueta_grupo(cuentas_1),
                "cuentas": [
                    {
                        "id": c.id,
                        "cuenta": c.cuenta_contable,
                        "nombre_cuenta": c.descripcion,
                    }
                    for c in sorted(cuentas_1, key=lambda x: x.cuenta_contable)
                ],
            },
            "grupo_2": {
                "etiqueta": cls._etiqueta_grupo(cuentas_2),
                "cuentas": [
                    {
                        "id": c.id,
                        "cuenta": c.cuenta_contable,
                        "nombre_cuenta": c.descripcion,
                    }
                    for c in sorted(cuentas_2, key=lambda x: x.cuenta_contable)
                ],
            },
        }

    @classmethod
    def _suma_grupo(
        cls, anio: int, mes: int, cuenta_ids: list[int], valor_de: str
    ) -> Decimal:
        """
        Total del grupo en un mes.

        Expande mayores a detalle (misma lógica que cuenta–período) para que
        seleccionar una cuenta padre sume los movimientos de sus hijas.
        """
        cuentas = cls.validar_cuentas(cuenta_ids)
        ids_saldo = ids_detalle_para_saldos(cuenta_ids)
        agg = cls.consolidar_por_cuenta(
            cls.agregar_saldos_periodo(anio, mes, ids_saldo)
        )
        total = Decimal("0")
        for cuenta in cuentas:
            total += cls.valor_cuenta_desde_agg(cuenta, agg, valor_de)
        return total

    @classmethod
    def calcular_datos(cls, user, params: dict[str, Any]) -> dict[str, Any]:
        """Recorre los 12 meses del año y compara totales de ambos grupos."""
        cls.validar_permiso(user)
        anio, mes_referencia = params["periodo"]
        cls.validar_periodo(anio, mes_referencia)
        meta = cls._meta_grupos(params)

        filas = []
        totales = {"grupo_1": Decimal("0"), "grupo_2": Decimal("0")}
        for mes in range(1, 13):
            g1 = cls._suma_grupo(anio, mes, params["cuentas_1"], params["valor_de"])
            g2 = cls._suma_grupo(anio, mes, params["cuentas_2"], params["valor_de"])
            diff = g1 - g2
            pct = cls.porcentaje_variacion(g1, g2)
            totales["grupo_1"] += g1
            totales["grupo_2"] += g2
            filas.append(
                {
                    "mes": mes,
                    "mes_nombre": nombre_mes_largo(mes),
                    "grupo_1": float(g1),
                    "grupo_2": float(g2),
                    "diferencia": float(diff),
                    "porcentaje": float(pct) if pct is not None else None,
                }
            )
        # Solo meses con movimiento en algún grupo (evita 12 filas en cero).
        filas = [f for f in filas if f["grupo_1"] != 0 or f["grupo_2"] != 0]
        diff_total = totales["grupo_1"] - totales["grupo_2"]
        pct_total = cls.porcentaje_variacion(totales["grupo_1"], totales["grupo_2"])
        return {
            "periodo": {"anio": anio, "mes": params["periodo"][1]},
            "valor_de": params["valor_de"],
            "etiquetas_grupo": {
                "grupo_1": meta["grupo_1"]["etiqueta"],
                "grupo_2": meta["grupo_2"]["etiqueta"],
            },
            "grupos": meta,
            "filas": filas,
            "totales": {
                "grupo_1": float(totales["grupo_1"]),
                "grupo_2": float(totales["grupo_2"]),
                "diferencia": float(diff_total),
                "porcentaje": float(pct_total) if pct_total is not None else None,
            },
            "fecha_generacion": timezone.now().isoformat(),
        }

    @classmethod
    def build_report_context(cls, user, query_params, request=None) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        anio, mes = params["periodo"]
        etq1 = data["etiquetas_grupo"]["grupo_1"]
        etq2 = data["etiquetas_grupo"]["grupo_2"]
        return {
            "titulo_informe": "Comparativo grupos de cuentas",
            **data,
            **cls.empresa_context(request),
            "subtitulo_informe": f"Año {anio}",
            "etiqueta_grupo_1": etq1,
            "etiqueta_grupo_2": etq2,
            "filtros_filas": [
                ("Año", str(anio), "Valor de", params["valor_de"]),
                ("Grupo 1", etq1, "Grupo 2", etq2),
            ],
            "sin_datos": len(data["filas"]) == 0,
            "etiqueta_periodo": f"Año {anio}",
            "fecha_generacion": datetime.now(),
            "params": params,
        }

    @classmethod
    def generar_json(cls, user, query_params) -> dict[str, Any]:
        data = cls.calcular_datos(user, cls.params_desde_query(query_params))
        return {
            "message": "Comparativo grupos de cuentas generado exitosamente",
            "data": data,
        }

    @classmethod
    def generar_pdf(cls, user, query_params, request=None):
        ctx = cls.build_report_context(user, query_params, request=request)
        html = render_to_string("pdf_templates/comparativo_grupos_cuentas.html", ctx)
        anio = ctx["params"]["periodo"][0]
        nombre = f"comparativo_grupos_cuentas_{anio}.pdf"
        return cls.generar_pdf_response(html, nombre, request=request)

    @classmethod
    def generar_excel(cls, user, query_params, request=None):
        from ewoa.contabilidad.services.comparativo_grupos_cuentas_excel_service import (
            ComparativoGruposCuentasExcelService,
        )

        ctx = cls.build_report_context(user, query_params, request=request)
        return ComparativoGruposCuentasExcelService.export_excel(ctx)
