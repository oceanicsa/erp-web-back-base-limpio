"""
Informe de compras de activos fijos (HU-AF-04).

Fuente: únicamente ``ctm_activo_fijo_documento`` (RN-10).
Excluye documentos anulados. Presentación agrupada por bodega.
GET ``/api/contabilidad/informe/compras-activo-fijo/?formato=json|pdf|excel``
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.db.models import QuerySet, Sum
from django.http import FileResponse, HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.contabilidad.errors.errores_informe_compras_activo_fijo import (
    InformeComprasActivoFijoDatosInvalidosError,
    InformeComprasActivoFijoPermissionError,
)
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.services.informe_compras_activo_fijo_excel_service import (
    InformeComprasActivoFijoExcelService,
)
from ewoa.core.utils.exporter_excel_pdf import get_logo_por_defecto
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

logger = logging.getLogger(__name__)

_PERMISO = "contabilidad.view_activofijodocumento"
_PLANTILLA = "pdf_templates/informe_compras_activo_fijo.html"
_FORMATOS_VALIDOS = frozenset({"json", "pdf", "excel"})
_FORMATO_DEFAULT = "json"


class InformeComprasActivoFijoService:
    """Consulta / PDF / Excel del informe de compras de AF."""

    @staticmethod
    def _validar_permiso(user) -> None:
        if user is None or not getattr(user, "is_authenticated", False):
            raise InformeComprasActivoFijoPermissionError()
        if getattr(user, "is_superuser", False):
            return
        if not user.has_perm(_PERMISO):
            raise InformeComprasActivoFijoPermissionError()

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
        raise InformeComprasActivoFijoDatosInvalidosError(
            f"El campo {field} no es una fecha válida (AAAA-MM-DD).",
            field=field,
        )

    @classmethod
    def _parse_bodegas(cls, query_params) -> list[int]:
        ids: list[int] = []
        raw_list: list[str] = []
        if hasattr(query_params, "getlist"):
            raw_list.extend(query_params.getlist("bodega_id") or [])
            raw_list.extend(query_params.getlist("bodegas") or [])
        for key in ("bodega_id", "bodegas"):
            single = query_params.get(key)
            if single not in (None, "") and single not in raw_list:
                raw_list.append(str(single))
        for part in raw_list:
            for token in str(part).replace(";", ",").split(","):
                token = token.strip()
                if not token:
                    continue
                try:
                    ids.append(int(token))
                except (TypeError, ValueError) as exc:
                    raise InformeComprasActivoFijoDatosInvalidosError(
                        "bodega_id / bodegas debe ser numérico.",
                        field="bodega_id",
                    ) from exc
        # dedupe preserve order
        vistos: set[int] = set()
        unicos: list[int] = []
        for bodega_id in ids:
            if bodega_id in vistos:
                continue
            vistos.add(bodega_id)
            unicos.append(bodega_id)
        return unicos

    @classmethod
    def parse_formato(cls, query_params) -> str:
        formato = (query_params.get("formato") or _FORMATO_DEFAULT).strip().lower()
        if formato not in _FORMATOS_VALIDOS:
            raise InformeComprasActivoFijoDatosInvalidosError(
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
        if fecha_inicial and fecha_final and fecha_inicial > fecha_final:
            raise InformeComprasActivoFijoDatosInvalidosError(
                "La fecha inicial no puede ser mayor que la fecha final.",
                field="fecha_inicial",
            )
        return {
            "fecha_inicial": fecha_inicial,
            "fecha_final": fecha_final,
            "bodega_ids": cls._parse_bodegas(query_params),
        }

    @classmethod
    def _queryset(cls, params: dict[str, Any]) -> QuerySet:
        qs = ActivoFijoDocumento.objects.select_related(
            "documento",
            "documento__tercero",
            "bodega",
            "activo_fijo",
            "activo_fijo__regla_depreciacion",
        ).filter(documento__anulado=False)
        if params["fecha_inicial"]:
            qs = qs.filter(documento__fecha__gte=params["fecha_inicial"])
        if params["fecha_final"]:
            qs = qs.filter(documento__fecha__lte=params["fecha_final"])
        if params["bodega_ids"]:
            qs = qs.filter(bodega_id__in=params["bodega_ids"])
        return qs.order_by(
            "bodega__descripcion",
            "bodega_id",
            "documento__fecha",
            "documento__prefijo",
            "documento__numero_documento",
            "id",
        )

    @staticmethod
    def _numero_factura(documento) -> str:
        prefijo = (documento.prefijo or "").strip()
        numero = documento.numero_documento
        if prefijo:
            return f"{prefijo}-{numero}"
        return str(numero)

    @staticmethod
    def _tercero_desc(documento) -> str:
        tercero = documento.tercero
        if not tercero:
            return ""
        return (
            getattr(tercero, "nombre_persona_o_empresa", None)
            or getattr(tercero, "descripcion", None)
            or getattr(tercero, "identificacion", None)
            or str(tercero.pk)
        )

    @classmethod
    def _filas(cls, qs: QuerySet) -> list[dict[str, Any]]:
        filas: list[dict[str, Any]] = []
        for linea in qs:
            doc = linea.documento
            af = linea.activo_fijo
            tipo = af.regla_depreciacion if af else None
            cantidad = linea.cantidad or Decimal("0")
            valor_unitario = linea.valor_unitario or Decimal("0")
            descuento_total = linea.descuento_total or Decimal("0")
            subtotal_linea = cantidad * valor_unitario
            filas.append(
                {
                    "fecha": doc.fecha.isoformat() if doc.fecha else "",
                    "fecha_fmt": doc.fecha.strftime("%d/%m/%Y") if doc.fecha else "",
                    "numero_factura": cls._numero_factura(doc),
                    "documento_id": doc.id,
                    "tercero": cls._tercero_desc(doc),
                    "bodega_id": linea.bodega_id,
                    "bodega": getattr(linea.bodega, "descripcion", "") or "",
                    "tipo_activo_fijo": getattr(tipo, "descripcion", "") or "",
                    "activo_fijo_codigo": getattr(af, "codigo", "") or "",
                    "activo_fijo": getattr(af, "descripcion", "") or "",
                    "activo_fijo_id": linea.activo_fijo_id,
                    "cantidad": cantidad,
                    "valor_unitario": valor_unitario,
                    "descuento_total": descuento_total,
                    "porcentaje_iva": linea.porcentaje_iva or Decimal("0"),
                    "valor_iva": linea.valor_iva or Decimal("0"),
                    "subtotal": subtotal_linea,
                    "valor_total": linea.valor_total or Decimal("0"),
                }
            )
        return filas

    @classmethod
    def _subtotales_filas(cls, filas: list[dict[str, Any]]) -> dict[str, Any]:
        descuento = sum(
            (f.get("descuento_total") or Decimal("0") for f in filas),
            Decimal("0"),
        )
        iva = sum((f.get("valor_iva") or Decimal("0") for f in filas), Decimal("0"))
        total = sum((f.get("valor_total") or Decimal("0") for f in filas), Decimal("0"))
        return {
            "descuento": descuento,
            "iva": iva,
            "total": total,
            "total_registros": len(filas),
        }

    @classmethod
    def _grupos_por_bodega(cls, filas: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Agrupación tipo sección (mismo patrón que informe gastos / saldos)."""
        grupos: list[dict[str, Any]] = []
        indice: dict[Any, dict[str, Any]] = {}
        for fila in filas:
            clave = fila.get("bodega_id")
            grupo = indice.get(clave)
            if grupo is None:
                grupo = {
                    "bodega_id": clave,
                    "bodega": fila.get("bodega") or "Sin bodega",
                    "filas": [],
                }
                indice[clave] = grupo
                grupos.append(grupo)
            grupo["filas"].append(fila)
        for grupo in grupos:
            grupo["subtotales"] = cls._subtotales_filas(grupo["filas"])
        return grupos

    @classmethod
    def _totales(cls, qs: QuerySet, filas: list[dict[str, Any]]) -> dict[str, Any]:
        agregados = qs.aggregate(
            tot_descuento=Sum("descuento_total"),
            tot_iva=Sum("valor_iva"),
            tot_total=Sum("valor_total"),
        )
        return {
            "descuento": Decimal(str(agregados["tot_descuento"] or 0)),
            "iva": Decimal(str(agregados["tot_iva"] or 0)),
            "total": Decimal(str(agregados["tot_total"] or 0)),
            "total_registros": len(filas),
        }

    @staticmethod
    def _serializar_fila(fila: dict[str, Any]) -> dict[str, Any]:
        return {
            **fila,
            "cantidad": str(fila["cantidad"]),
            "valor_unitario": str(fila["valor_unitario"]),
            "descuento_total": str(fila["descuento_total"]),
            "porcentaje_iva": str(fila["porcentaje_iva"]),
            "valor_iva": str(fila["valor_iva"]),
            "subtotal": str(fila["subtotal"]),
            "valor_total": str(fila["valor_total"]),
        }

    @classmethod
    def _serializar_grupos(cls, grupos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for grupo in grupos:
            subt = grupo["subtotales"]
            out.append(
                {
                    "bodega_id": grupo["bodega_id"],
                    "bodega": grupo["bodega"],
                    "filas": [cls._serializar_fila(f) for f in grupo["filas"]],
                    "subtotales": {
                        "descuento": str(subt["descuento"]),
                        "iva": str(subt["iva"]),
                        "total": str(subt["total"]),
                        "total_registros": subt["total_registros"],
                    },
                }
            )
        return out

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
    def _etiqueta_filtros(cls, params: dict[str, Any], filas: list[dict]) -> dict:
        fi = params["fecha_inicial"]
        ff = params["fecha_final"]
        fecha_txt = None
        if fi and ff:
            fecha_txt = f"{fi.strftime('%d/%m/%Y')} — {ff.strftime('%d/%m/%Y')}"
        elif fi:
            fecha_txt = f"Desde {fi.strftime('%d/%m/%Y')}"
        elif ff:
            fecha_txt = f"Hasta {ff.strftime('%d/%m/%Y')}"

        if params["bodega_ids"]:
            nombres = sorted({f["bodega"] for f in filas if f.get("bodega")})
            bodegas_txt = (
                ", ".join(nombres)
                if nombres
                else ", ".join(str(b) for b in params["bodega_ids"])
            )
        else:
            bodegas_txt = "Todas"

        filtros_filas: list[tuple] = []
        if fecha_txt:
            filtros_filas.append(("Fecha", fecha_txt, "Bodega(s)", bodegas_txt))
        elif params["bodega_ids"]:
            filtros_filas.append(("Bodega(s)", bodegas_txt, "", ""))
        # Sin fecha ni bodega específica: no se muestra barra de filtros.

        filtros = {
            "fecha": fecha_txt or "",
            "fecha_inicial": fi.isoformat() if fi else "",
            "fecha_final": ff.isoformat() if ff else "",
            "bodegas": bodegas_txt,
            "bodega_ids": params["bodega_ids"],
            "filtros_filas": filtros_filas,
        }
        return filtros

    @classmethod
    def build_report_context(cls, request) -> dict[str, Any]:
        cls._validar_permiso(request.user)
        params = cls.parse_params(request.query_params)
        qs = cls._queryset(params)
        filas = cls._filas(qs)
        grupos = cls._grupos_por_bodega(filas)
        totales = cls._totales(qs, filas)
        filtros = cls._etiqueta_filtros(params, filas)
        empresa = (
            DocumentoImpresionService.get_datos_empresa(request) if request else {}
        )
        logo_ctx = cls._logo_context(request)
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        return {
            "titulo_informe": "Compras de activos fijos",
            "empresa": empresa,
            **logo_ctx,
            "filtros": filtros,
            "filtros_filas": filtros["filtros_filas"],
            "filas": filas,
            "grupos": grupos,
            "totales": totales,
            "total_registros": totales["total_registros"],
            "sin_datos": len(filas) == 0,
            "fecha_generacion": timezone.localtime(timezone.now()),
            "nombre_pdf": f"compras_activos_fijos_{stamp}.pdf",
            "nombre_excel": f"compras_activos_fijos_{stamp}.xlsx",
        }

    @classmethod
    def consultar(cls, request) -> dict[str, Any]:
        ctx = cls.build_report_context(request)
        return {
            "message": "Informe de compras de activos fijos",
            "data": {
                "filtros": ctx["filtros"],
                "grupos": cls._serializar_grupos(ctx["grupos"]),
                "filas": [cls._serializar_fila(f) for f in ctx["filas"]],
                "totales": {
                    "descuento": str(ctx["totales"]["descuento"]),
                    "iva": str(ctx["totales"]["iva"]),
                    "total": str(ctx["totales"]["total"]),
                    "total_registros": ctx["totales"]["total_registros"],
                },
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
            logger.exception("Error generando PDF compras activos fijos")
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
        return InformeComprasActivoFijoExcelService.export_excel(ctx)
