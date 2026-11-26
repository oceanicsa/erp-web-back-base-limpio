"""
Informe de gastos (HU-03).

Fuente: ``inm_documento_gasto`` (GastoDocumento).
GET ``/api/inventario/informe-gastos/?formato=json|pdf|excel``

RN-09: solo facturas no anuladas.
RN-10: sin categoría → «Sin categoría».
RN-11: siempre desagrega base / IVA / consumo.
La participación % se muestra en dona SVG (mismo patrón PDF que saldos/kardex)
y dona Excel (xlsxwriter), no como columna de tabla.
"""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from typing import Any

from django.db.models import QuerySet, Sum
from django.http import FileResponse, HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.core.constants.informe_chart_colors import INFORME_DONA_PALETTE
from ewoa.core.utils.exporter_excel_pdf import get_logo_por_defecto
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_informe_gastos import (
    InformeGastosDatosInvalidosError,
    InformeGastosPermissionError,
)
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.informe_gastos_excel_service import (
    InformeGastosExcelService,
)
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)

_PERMISO = "inventory.view_gastodocumento"
_PERMISO_ALT = "inventory.view_gasto"
_PLANTILLA = "pdf_templates/informe_gastos.html"
_FORMATOS_VALIDOS = frozenset({"json", "pdf", "excel"})
_FORMATO_DEFAULT = "json"
_SIN_CATEGORIA = "Sin categoría"
_CENT = Decimal("0.01")
_CERO = Decimal("0")
_CLASES_COMPRA = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
    }
)
# Paleta dona PDF alineada con dashboard Oceanic (informes).
_PALETA_DONA = tuple(INFORME_DONA_PALETTE)


def _q(valor: Decimal) -> Decimal:
    return valor.quantize(_CENT, rounding=ROUND_HALF_UP)


class InformeGastosService:
    @staticmethod
    def _validar_permiso(user) -> None:
        if user is None or not getattr(user, "is_authenticated", False):
            raise InformeGastosPermissionError()
        if getattr(user, "is_superuser", False):
            return
        if user.has_perm(_PERMISO) or user.has_perm(_PERMISO_ALT):
            return
        raise InformeGastosPermissionError()

    @staticmethod
    def _parse_fecha(raw: Any, field: str) -> date | None:
        if raw in (None, ""):
            return None
        texto = str(raw).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(texto, fmt).date()
            except ValueError:
                continue
        raise InformeGastosDatosInvalidosError(
            f"El campo {field} no es una fecha válida (AAAA-MM-DD).",
            field=field,
        )

    @staticmethod
    def _parse_int(raw: Any, field: str) -> int | None:
        if raw in (None, ""):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError) as exc:
            raise InformeGastosDatosInvalidosError(
                f"El campo {field} debe ser numérico.",
                field=field,
            ) from exc

    @classmethod
    def parse_formato(cls, query_params) -> str:
        formato = (query_params.get("formato") or _FORMATO_DEFAULT).strip().lower()
        if formato not in _FORMATOS_VALIDOS:
            raise InformeGastosDatosInvalidosError(
                "El formato debe ser json, pdf o excel.",
                field="formato",
            )
        return formato

    @classmethod
    def parse_params(cls, query_params) -> dict[str, Any]:
        fecha_inicial = cls._parse_fecha(
            query_params.get("fecha_inicial"), "fecha_inicial"
        )
        fecha_final = cls._parse_fecha(query_params.get("fecha_final"), "fecha_final")
        if not fecha_inicial:
            raise InformeGastosDatosInvalidosError(
                "La fecha inicial es obligatoria.",
                field="fecha_inicial",
            )
        if not fecha_final:
            raise InformeGastosDatosInvalidosError(
                "La fecha final es obligatoria.",
                field="fecha_final",
            )
        if fecha_inicial > fecha_final:
            raise InformeGastosDatosInvalidosError(
                "La fecha inicial no puede ser mayor que la fecha final.",
                field="fecha_inicial",
            )
        return {
            "fecha_inicial": fecha_inicial,
            "fecha_final": fecha_final,
            "tercero_id": cls._parse_int(
                query_params.get("tercero_id") or query_params.get("tercero"),
                "tercero_id",
            ),
            "categoria_id": cls._parse_int(
                query_params.get("categoria_id") or query_params.get("categoria"),
                "categoria_id",
            ),
            "gasto_id": cls._parse_int(
                query_params.get("gasto_id") or query_params.get("gasto"),
                "gasto_id",
            ),
        }

    @classmethod
    def _queryset(cls, params: dict[str, Any]) -> QuerySet:
        qs = GastoDocumento.objects.select_related(
            "documento",
            "documento__tercero",
            "documento__tipo_de_documento",
            "gasto",
            "gasto__categoria",
        ).filter(
            documento__anulado=False,  # RN-09
            documento__fecha__gte=params["fecha_inicial"],
            documento__fecha__lte=params["fecha_final"],
            documento__tipo_de_documento__clase_documento__in=_CLASES_COMPRA,
        )
        if params["tercero_id"]:
            qs = qs.filter(documento__tercero_id=params["tercero_id"])
        if params["gasto_id"]:
            qs = qs.filter(gasto_id=params["gasto_id"])
        if params["categoria_id"]:
            qs = qs.filter(gasto__categoria_id=params["categoria_id"])
        return qs

    @classmethod
    def _agregar_por_gasto(cls, qs: QuerySet) -> list[dict[str, Any]]:
        """Una fila por gasto (suma líneas) — RN-11 desagregado."""
        agregados = (
            qs.values(
                "gasto_id",
                "gasto__codigo",
                "gasto__nombre",
                "gasto__categoria_id",
                "gasto__categoria__nombre",
            )
            .annotate(
                valor_base=Sum("valor_base"),
                valor_iva=Sum("valor_iva"),
                valor_consumo=Sum("valor_consumo"),
                valor_total=Sum("valor_total"),
            )
            .order_by("gasto__categoria__nombre", "gasto__nombre", "gasto_id")
        )
        filas: list[dict[str, Any]] = []
        for row in agregados:
            cat_id = row["gasto__categoria_id"]
            cat_nombre = row["gasto__categoria__nombre"] or _SIN_CATEGORIA
            if not cat_id:
                cat_nombre = _SIN_CATEGORIA
            filas.append(
                {
                    "gasto_id": row["gasto_id"],
                    "gasto_codigo": row["gasto__codigo"] or "",
                    "gasto": row["gasto__nombre"] or "",
                    "categoria_id": cat_id,
                    "categoria": cat_nombre,
                    "valor_base": _q(Decimal(str(row["valor_base"] or 0))),
                    "valor_iva": _q(Decimal(str(row["valor_iva"] or 0))),
                    "valor_consumo": _q(Decimal(str(row["valor_consumo"] or 0))),
                    "valor_total": _q(Decimal(str(row["valor_total"] or 0))),
                }
            )
        return filas

    @classmethod
    def _aplicar_participacion(
        cls, filas: list[dict[str, Any]], total_general: Decimal
    ) -> None:
        for fila in filas:
            if total_general > 0:
                pct = (fila["valor_total"] / total_general) * Decimal("100")
                fila["porcentaje_participacion"] = _q(pct)
            else:
                fila["porcentaje_participacion"] = _CERO

    @classmethod
    def _agrupar_por_categoria(
        cls, filas: list[dict[str, Any]], total_general: Decimal
    ) -> list[dict[str, Any]]:
        buckets: dict[tuple, list] = defaultdict(list)
        for fila in filas:
            key = (fila.get("categoria_id"), fila.get("categoria") or _SIN_CATEGORIA)
            buckets[key].append(fila)

        def sort_key(item):
            cat_id, cat_nombre = item[0]
            # Sin categoría al final
            if cat_id is None or cat_nombre == _SIN_CATEGORIA:
                return (1, cat_nombre)
            return (0, cat_nombre)

        grupos: list[dict[str, Any]] = []
        for (cat_id, cat_nombre), filas_g in sorted(buckets.items(), key=sort_key):
            sub_base = sum((f["valor_base"] for f in filas_g), _CERO)
            sub_iva = sum((f["valor_iva"] for f in filas_g), _CERO)
            sub_cons = sum((f["valor_consumo"] for f in filas_g), _CERO)
            sub_tot = sum((f["valor_total"] for f in filas_g), _CERO)
            pct = (
                _q((sub_tot / total_general) * Decimal("100"))
                if total_general > 0
                else _CERO
            )
            grupos.append(
                {
                    "categoria_id": cat_id,
                    "categoria": cat_nombre,
                    "filas": filas_g,
                    "subtotales": {
                        "valor_base": _q(sub_base),
                        "valor_iva": _q(sub_iva),
                        "valor_consumo": _q(sub_cons),
                        "valor_total": _q(sub_tot),
                        "porcentaje_participacion": pct,
                        "total_registros": len(filas_g),
                    },
                }
            )
        return grupos

    @classmethod
    def _totales(cls, filas: list[dict[str, Any]]) -> dict[str, Any]:
        base = sum((f["valor_base"] for f in filas), _CERO)
        iva = sum((f["valor_iva"] for f in filas), _CERO)
        cons = sum((f["valor_consumo"] for f in filas), _CERO)
        total = sum((f["valor_total"] for f in filas), _CERO)
        return {
            "valor_base": _q(base),
            "valor_iva": _q(iva),
            "valor_consumo": _q(cons),
            "total": _q(total),
            "total_registros": len(filas),
        }

    @staticmethod
    def _calcular_arc_path(
        angulo_inicio: float,
        angulo_fin: float,
        radio: int = 40,
        cx: int = 50,
        cy: int = 50,
    ) -> str:
        """
        Path SVG de un arco de dona (mismo criterio que SaldosResumidoService).

        viewBox 0..100, radio 40, stroke-width 12 en la plantilla PDF.
        """
        start_rad = math.radians(angulo_inicio - 90)
        end_rad = math.radians(angulo_fin - 90)
        x1 = cx + radio * math.cos(start_rad)
        y1 = cy + radio * math.sin(start_rad)
        x2 = cx + radio * math.cos(end_rad)
        y2 = cy + radio * math.sin(end_rad)
        large_arc = 1 if (angulo_fin - angulo_inicio) > 180 else 0
        return (
            f"M {x1:.2f} {y1:.2f} A {radio} {radio} 0 {large_arc} 1 {x2:.2f} {y2:.2f}"
        )

    @classmethod
    def _series_participacion_categorias(
        cls, grupos: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        Series para la dona estándar (PDF saldos/kardex + Excel doughnut).

        Por cada categoría: % participación, ``arc_path`` y colores de paleta.
        """
        series: list[dict[str, Any]] = []
        angulo_acumulado = 0.0
        for i, grupo in enumerate(grupos):
            st = grupo.get("subtotales") or {}
            pct = Decimal(str(st.get("porcentaje_participacion") or 0))
            valor = Decimal(str(st.get("valor_total") or 0))
            if pct <= 0 and valor <= 0:
                continue
            pct_float = float(pct)
            angulo_segmento = min((pct_float / 100.0) * 360.0, 359.9)
            angulo_fin = angulo_acumulado + angulo_segmento
            paleta = _PALETA_DONA[i % len(_PALETA_DONA)]
            series.append(
                {
                    "categoria": grupo.get("categoria") or _SIN_CATEGORIA,
                    "valor_total": _q(valor),
                    "valor_fmt": formato_colombiano(float(valor)),
                    "porcentaje": round(pct_float, 1),
                    "porcentaje_dec": _q(pct),
                    "arc_path": cls._calcular_arc_path(angulo_acumulado, angulo_fin),
                    "color": paleta["principal"],
                    "color_oscuro": paleta["oscuro"],
                    "color_claro": paleta["claro"],
                    "color_gradiente": paleta["gradiente"],
                    "bg_light": paleta["bg_light"],
                    "bg_dark": paleta["bg_dark"],
                }
            )
            angulo_acumulado = angulo_fin
        return series

    @classmethod
    def _logo_context(cls, request) -> dict[str, str]:
        logo_ctx = (
            DocumentoImpresionService.get_logo_context(request) if request else {}
        )
        if logo_ctx.get("logo_base64"):
            return logo_ctx
        try:
            logo = get_logo_por_defecto()
            mime = "image/jpeg" if (logo or "").startswith("/9j/") else "image/png"
            return {"logo_base64": logo, "logo_mime_type": mime}
        except Exception:
            return {"logo_base64": "", "logo_mime_type": ""}

    @classmethod
    def _etiqueta_filtros(cls, params: dict[str, Any]) -> dict:
        fi = params["fecha_inicial"]
        ff = params["fecha_final"]
        fecha_txt = f"{fi.strftime('%d/%m/%Y')} — {ff.strftime('%d/%m/%Y')}"

        filtros_filas: list[tuple] = [("Fecha", fecha_txt, "", "")]
        extras: list[tuple[str, str]] = []

        if params["tercero_id"]:
            extras.append(("Tercero", str(params["tercero_id"])))
        if params["categoria_id"]:
            extras.append(("Categoría", str(params["categoria_id"])))
        if params["gasto_id"]:
            extras.append(("Gasto", str(params["gasto_id"])))

        # Emparejar extras de a dos columnas
        i = 0
        while i < len(extras):
            a, va = extras[i]
            if i + 1 < len(extras):
                b, vb = extras[i + 1]
                filtros_filas.append((a, va, b, vb))
                i += 2
            else:
                filtros_filas.append((a, va, "", ""))
                i += 1

        # Enriquecer etiquetas de filtros con nombres si es posible
        cls._enriquecer_filtros_nombres(params, filtros_filas)

        return {
            "fecha": fecha_txt,
            "fecha_inicial": fi.isoformat(),
            "fecha_final": ff.isoformat(),
            "tercero_id": params["tercero_id"],
            "categoria_id": params["categoria_id"],
            "gasto_id": params["gasto_id"],
            "filtros_filas": filtros_filas,
        }

    @staticmethod
    def _enriquecer_filtros_nombres(params: dict, filtros_filas: list) -> None:
        try:
            if params.get("tercero_id"):
                from ewoa.common.models.tercero import Tercero

                t = Tercero.objects.filter(pk=params["tercero_id"]).first()
                if t:
                    nombre = (
                        getattr(t, "nombre_persona_o_empresa", None)
                        or getattr(t, "descripcion", None)
                        or str(t.pk)
                    )
                    for i, fila in enumerate(filtros_filas):
                        if fila[0] == "Tercero":
                            filtros_filas[i] = (fila[0], nombre, fila[2], fila[3])
                        if fila[2] == "Tercero":
                            filtros_filas[i] = (fila[0], fila[1], fila[2], nombre)
            if params.get("categoria_id"):
                from ewoa.inventory.models.gasto import CategoriaGasto

                c = CategoriaGasto.objects.filter(pk=params["categoria_id"]).first()
                if c:
                    for i, fila in enumerate(filtros_filas):
                        if fila[0] == "Categoría":
                            filtros_filas[i] = (fila[0], c.nombre, fila[2], fila[3])
                        if fila[2] == "Categoría":
                            filtros_filas[i] = (fila[0], fila[1], fila[2], c.nombre)
            if params.get("gasto_id"):
                from ewoa.inventory.models.gasto import Gasto

                g = Gasto.objects.filter(pk=params["gasto_id"]).first()
                if g:
                    for i, fila in enumerate(filtros_filas):
                        if fila[0] == "Gasto":
                            filtros_filas[i] = (fila[0], g.nombre, fila[2], fila[3])
                        if fila[2] == "Gasto":
                            filtros_filas[i] = (fila[0], fila[1], fila[2], g.nombre)
        except Exception:
            pass

    @classmethod
    def build_report_context(cls, request) -> dict[str, Any]:
        cls._validar_permiso(request.user)
        params = cls.parse_params(request.query_params)
        qs = cls._queryset(params)
        filas = cls._agregar_por_gasto(qs)
        totales = cls._totales(filas)
        cls._aplicar_participacion(filas, totales["total"])
        grupos = cls._agrupar_por_categoria(filas, totales["total"])
        grafico_series = cls._series_participacion_categorias(grupos)
        filtros = cls._etiqueta_filtros(params)
        empresa = (
            DocumentoImpresionService.get_datos_empresa(request) if request else {}
        )
        logo_ctx = cls._logo_context(request)
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        return {
            "titulo_informe": "Informe de gastos",
            "empresa": empresa,
            **logo_ctx,
            "filtros": filtros,
            "filtros_filas": filtros["filtros_filas"],
            "filas": filas,
            "grupos": grupos,
            "grafico_participacion": grafico_series,
            "totales": totales,
            "total_registros": totales["total_registros"],
            "sin_datos": len(filas) == 0,
            "fecha_generacion": timezone.localtime(timezone.now()),
            "nombre_pdf": f"informe_gastos_{stamp}.pdf",
            "nombre_excel": f"informe_gastos_{stamp}.xlsx",
        }

    @staticmethod
    def _serialize_montos(d: dict) -> dict:
        out = {}
        for k, v in d.items():
            if isinstance(v, Decimal):
                out[k] = str(v)
            else:
                out[k] = v
        return out

    @classmethod
    def consultar(cls, request) -> dict[str, Any]:
        ctx = cls.build_report_context(request)
        return {
            "message": "Informe de gastos",
            "data": {
                "filtros": ctx["filtros"],
                "grupos": [
                    {
                        "categoria_id": g["categoria_id"],
                        "categoria": g["categoria"],
                        "filas": [cls._serialize_montos(f) for f in g["filas"]],
                        "subtotales": cls._serialize_montos(g["subtotales"]),
                    }
                    for g in ctx["grupos"]
                ],
                "filas": [cls._serialize_montos(f) for f in ctx["filas"]],
                "totales": cls._serialize_montos(ctx["totales"]),
                "grafico_participacion": [
                    cls._serialize_montos(s) for s in ctx["grafico_participacion"]
                ],
                "sin_datos": ctx["sin_datos"],
            },
        }

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        ctx = cls.build_report_context(request)
        html = render_to_string(_PLANTILLA, ctx)
        try:
            pdf_bytes = HTML(
                string=html,
                base_url=request.build_absolute_uri("/"),
            ).write_pdf()
        except Exception:
            logger.exception("Error generando PDF informe de gastos")
            raise
        return FileResponse(
            BytesIO(pdf_bytes),
            as_attachment=True,
            filename=ctx["nombre_pdf"],
            content_type="application/pdf",
        )

    @classmethod
    def generar_excel(cls, request) -> HttpResponse:
        ctx = cls.build_report_context(request)
        return InformeGastosExcelService.export_excel(ctx)
