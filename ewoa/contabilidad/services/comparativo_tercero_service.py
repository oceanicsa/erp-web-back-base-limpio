"""Informe comparativo por tercero.

Muestra el movimiento neto mensual (débitos − créditos) de cada NIT dentro de
las cuentas indicadas para un año calendario. Soporta JSON, PDF y Excel.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from django.template.loader import render_to_string
from django.utils import timezone

from ewoa.common.models.tercero import Tercero
from ewoa.common.utils.meses_utils import nombre_mes_corto
from ewoa.contabilidad.errors.errores_informe_comparativo import (
    ComparativoDatoRequeridoError,
)
from ewoa.contabilidad.services.comparativo_contable_base import ComparativoContableBase
from ewoa.contabilidad.utils.puc_cuenta import (
    expandir_cuentas_detalle,
    ids_detalle_para_saldos,
)
from ewoa.utils.request_parsers import parse_int_param


class ComparativoTerceroService(ComparativoContableBase):
    """Comparativo anual cuenta × tercero con columnas por mes."""

    TITULO_DEFAULT = "Comparativo de Terceros"

    @classmethod
    def params_desde_query(cls, query_params) -> dict[str, Any]:
        """Parsea ``anio``, ``cuenta_contable``, ``tercero`` y opciones de presentación."""
        anio = parse_int_param(query_params, "anio")
        if anio is None:
            raise ComparativoDatoRequeridoError("anio")

        cuenta_ids = cls.parse_int_list(query_params, "cuenta_contable")
        if not cuenta_ids:
            raise ComparativoDatoRequeridoError("cuenta_contable")

        tercero_ids = cls.parse_int_list(query_params, "tercero")
        titulo = (query_params.get("titulo") or cls.TITULO_DEFAULT).strip()
        valores_en_miles = cls.valores_en_miles_param(query_params, default=False)
        return {
            "anio": anio,
            "cuenta_ids": cuenta_ids,
            "tercero_ids": tercero_ids or None,
            "titulo": titulo or cls.TITULO_DEFAULT,
            "valores_en_miles": valores_en_miles,
        }

    @classmethod
    def calcular_datos(cls, user, params: dict[str, Any]) -> dict[str, Any]:
        """Agrupa movimientos del año por cuenta y tercero; devuelve estructura para informe."""
        cls.validar_permiso(user)
        if params["tercero_ids"]:
            cls.validar_terceros(params["tercero_ids"])

        cuentas = cls.validar_cuentas(params["cuenta_ids"])
        detail_ids = list(ids_detalle_para_saldos(params["cuenta_ids"]))
        matriz_det = cls.neto_mensual_por_cuenta_tercero(
            params["anio"],
            detail_ids,
            params["tercero_ids"],
        )
        det_to_sel: dict[int, int] = {}
        for cuenta_sel in cuentas:
            for det in expandir_cuentas_detalle([cuenta_sel.id]):
                det_to_sel[det.id] = cuenta_sel.id

        matriz: dict[int, dict[int, list[Decimal]]] = {}
        for det_id, por_tercero in matriz_det.items():
            sel_id = det_to_sel.get(det_id, det_id)
            for tid, meses_vals in por_tercero.items():
                bucket = matriz.setdefault(sel_id, {}).setdefault(
                    tid, [Decimal("0")] * 12
                )
                for i, v in enumerate(meses_vals):
                    bucket[i] += v
        en_miles = params["valores_en_miles"]
        tercero_ids = sorted(
            {tid for por_tercero in matriz.values() for tid in por_tercero}
        )
        terceros_map = {t.id: t for t in Tercero.objects.filter(id__in=tercero_ids)}

        grupos = []
        for cuenta in sorted(cuentas, key=lambda c: c.cuenta_contable):
            por_tercero = matriz.get(cuenta.id, {})
            filas = []
            totales_meses = [Decimal("0")] * 12
            for tercero_id in sorted(
                por_tercero,
                key=lambda tid: (
                    terceros_map.get(tid).descripcion if terceros_map.get(tid) else ""
                ),
            ):
                t_obj = terceros_map.get(tercero_id)
                meses = por_tercero[tercero_id]
                if not cls.tiene_movimiento(meses):
                    continue
                total = sum(meses)
                for i, v in enumerate(meses):
                    totales_meses[i] += v
                filas.append(
                    {
                        "nit": str(t_obj.identificacion) if t_obj else "",
                        "descripcion": t_obj.descripcion if t_obj else "",
                        "meses": cls.floats_informe(meses, en_miles),
                        "total": cls.float_informe(total, en_miles),
                    }
                )
            if not filas:
                continue
            grupos.append(
                {
                    "cuenta": cuenta.cuenta_contable,
                    "nombre_cuenta": cuenta.descripcion,
                    "filas": filas,
                    "totales_meses": cls.floats_informe(totales_meses, en_miles),
                    "total_general": cls.float_informe(sum(totales_meses), en_miles),
                }
            )

        return {
            "titulo": params["titulo"],
            "anio": params["anio"],
            "valores_en_miles": params["valores_en_miles"],
            "meses": [nombre_mes_corto(m) for m in range(1, 13)],
            "grupos": grupos,
            "fecha_generacion": timezone.now().isoformat(),
        }

    @classmethod
    def build_report_context(cls, user, query_params, request=None) -> dict[str, Any]:
        """Contexto Django para plantilla PDF/Excel (empresa, filtros, ``sin_datos``)."""
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        terceros_txt = (
            "Todos" if not params["tercero_ids"] else str(len(params["tercero_ids"]))
        )
        return {
            **data,
            **cls.empresa_context(request),
            "titulo_informe": params["titulo"],
            "subtitulo_informe": f"Año {params['anio']}",
            "tabla_font_size": cls.pdf_font_pt_tabla_meses(data["grupos"]),
            "filtros_filas": [
                (
                    "Año",
                    str(params["anio"]),
                    "Valores en miles",
                    "Sí" if params["valores_en_miles"] else "No",
                ),
                (
                    "Cuentas",
                    str(len(params["cuenta_ids"])),
                    "Terceros",
                    terceros_txt,
                ),
            ],
            "sin_datos": not any(g["filas"] for g in data["grupos"]),
            "fecha_generacion": datetime.now(),
            "params": params,
        }

    @classmethod
    def generar_json(cls, user, query_params) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        return {
            "message": "Comparativo por tercero generado exitosamente",
            "data": data,
        }

    @classmethod
    def generar_pdf(cls, user, query_params, request=None):
        ctx = cls.build_report_context(user, query_params, request=request)
        html = render_to_string("pdf_templates/comparativo_tercero.html", ctx)
        nombre = f"comparativo_tercero_{ctx['anio']}.pdf"
        return cls.generar_pdf_response(html, nombre, request=request)

    @classmethod
    def generar_excel(cls, user, query_params, request=None):
        from ewoa.contabilidad.services.comparativo_tercero_excel_service import (
            ComparativoTerceroExcelService,
        )

        ctx = cls.build_report_context(user, query_params, request=request)
        return ComparativoTerceroExcelService.export_excel(ctx)
