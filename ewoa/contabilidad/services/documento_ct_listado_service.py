"""PDF — relación de documentos contables (WeasyPrint + base_informe)."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

logger = logging.getLogger(__name__)

_PLANTILLA = "pdf_templates/listado_documentos_contables_relacion.html"


def _fmt_fecha_texto(fecha: str | None, *, vacio: str = "—") -> str:
    if not fecha:
        return vacio
    try:
        return datetime.strptime(fecha, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return fecha


class DocumentoCtListadoService:
    """Genera el PDF de relación de documentos contables con el estilo de informes ERP."""

    @classmethod
    def _filtros_display_from_request(cls, request) -> dict[str, str]:
        qp = request.query_params
        tipo_raw = qp.get("tipo_comprobante")
        tipo = (
            TipoComprobante.objects.filter(pk=tipo_raw).first()
            if tipo_raw not in (None, "")
            else None
        )
        tipo_txt = (
            f"{tipo.codigo} — {tipo.descripcion}"
            if tipo
            else (str(tipo_raw) if tipo_raw else "—")
        )

        fi = qp.get("fecha_inicial") or None
        ff = qp.get("fecha_final") or None
        if fi and ff:
            rango = f"{_fmt_fecha_texto(fi)} al {_fmt_fecha_texto(ff)}"
        elif fi:
            rango = f"Desde {_fmt_fecha_texto(fi)}"
        elif ff:
            rango = f"Hasta {_fmt_fecha_texto(ff)}"
        else:
            rango = "Todos los registros"

        ter = ""
        tercero_raw = qp.get("tercero")
        if tercero_raw not in (None, ""):
            t = Tercero.objects.filter(pk=tercero_raw).first()
            if t:
                ter = f"{getattr(t, 'identificacion', '')} — {getattr(t, 'descripcion', '')}"
            else:
                ter = str(tercero_raw)

        prefijo = (qp.get("prefijo") or "").strip()
        numero = qp.get("numero_documento")

        return {
            "tipo_comprobante": tipo_txt,
            "fecha_inicial": _fmt_fecha_texto(fi),
            "fecha_final": _fmt_fecha_texto(ff),
            "rango_fechas": rango,
            "prefijo": prefijo,
            "tercero": ter,
            "numero_documento": str(numero) if numero not in (None, "") else "",
        }

    @classmethod
    def _filas(cls, documentos: list[DocumentoCt]) -> list[dict[str, Any]]:
        estado_map = dict(EstadoEdicionDocumentoCtChoices.choices)
        filas: list[dict[str, Any]] = []
        for doc in documentos:
            tercero = doc.tercero
            filas.append(
                {
                    "tipo": f"{doc.tipo_comprobante.codigo} — {doc.tipo_comprobante.descripcion}",
                    "prefijo": doc.prefijo,
                    "numero": doc.numero_documento,
                    "fecha": _fmt_fecha_texto(doc.fecha_texto),
                    "tercero_nit": (
                        getattr(tercero, "identificacion", "") if tercero else ""
                    ),
                    "tercero_desc": (
                        getattr(tercero, "descripcion", "") if tercero else ""
                    ),
                    "estado": estado_map.get(
                        doc.estado_edicion, str(doc.estado_edicion)
                    ),
                    "anulado": "Sí" if doc.anulado else "No",
                    "total_debitos": doc.total_debitos or Decimal("0"),
                    "total_creditos": doc.total_creditos or Decimal("0"),
                    "descuadrado": "Sí" if doc.esta_descuadrado() else "No",
                }
            )
        return filas

    @classmethod
    def build_informe_bundle(cls, request) -> dict[str, Any]:
        queryset = DocumentoCtService.consultar(request.user, request.query_params)
        documentos = list(queryset)
        filtros_display = cls._filtros_display_from_request(request)
        filas = cls._filas(documentos)

        total_debitos = sum((row["total_debitos"] for row in filas), Decimal("0"))
        total_creditos = sum((row["total_creditos"] for row in filas), Decimal("0"))

        tipo_raw = request.query_params.get("tipo_comprobante", "DOC")
        tipo = TipoComprobante.objects.filter(pk=tipo_raw).first()
        codigo_tipo = (tipo.codigo if tipo else "DOC").replace("/", "_")

        fi_raw = request.query_params.get("fecha_inicial") or "inicio"
        ff_raw = request.query_params.get("fecha_final") or "fin"
        fi = str(fi_raw).replace("-", "")
        ff = str(ff_raw).replace("-", "")

        ctx: dict[str, Any] = {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "filtros": filtros_display,
            "titulo_informe": "Relación de documentos contables",
            "sin_datos": len(filas) == 0,
            "filas": filas,
            "total_debitos": total_debitos,
            "total_creditos": total_creditos,
        }

        filename_pdf = f"relacion_documentos_contables_{codigo_tipo}_{fi}_{ff}.pdf"
        return {"ctx": ctx, "template": _PLANTILLA, "filename_pdf": filename_pdf}

    @classmethod
    def generar_pdf(cls, request) -> FileResponse:
        bundle = cls.build_informe_bundle(request)
        html_string = render_to_string(bundle["template"], bundle["ctx"])
        try:
            pdf_bytes = HTML(
                string=html_string,
                base_url=request.build_absolute_uri("/"),
            ).write_pdf()
        except Exception as exc:
            logger.exception(
                "Error generando PDF relación documentos contables: %s", exc
            )
            raise

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{bundle["filename_pdf"]}"'
        return response
