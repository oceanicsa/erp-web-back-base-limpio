"""
PDF de listado — definir cierres contables.

Misma plantilla y dimensiones que el resto de informes contables
(``base_informe.html`` + WeasyPrint, carta, márgenes 10 mm).
"""

from __future__ import annotations

import logging
from datetime import datetime
from io import BytesIO
from typing import Any

from django.db.models import QuerySet
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.contabilidad.models.cierre_contable import CierreContable
from ewoa.contabilidad.services.cierre_contable_export_query import (
    _parse_cuentas_contables_cerrar,
    queryset_cierre_contable_export_desde_request,
)
from ewoa.core.utils.exporter_excel_pdf import (
    _resolver_filtros_y_order_export,
    get_logo_por_defecto,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

logger = logging.getLogger(__name__)

_PLANTILLA = "pdf_templates/cierre_contable_definir.html"

# Etiquetas legibles para query params de filtrado del listado.
_ETIQUETAS_FILTRO = {
    "descripcion": "Descripción",
    "descripcion__icontains": "Descripción",
    "activo": "Activo",
    "cuenta_de_cierre": "Cuenta de cierre",
    "cuenta_de_cierre_id": "Cuenta de cierre",
    "tipo_comprobante": "Tipo comprobante",
    "tipo_comprobante_id": "Tipo comprobante",
    "tercero_de_cierre": "Tercero de cierre",
    "tercero_de_cierre_id": "Tercero de cierre",
    "centro_costo_de_cierre": "Centro de costo",
    "centro_costo_de_cierre_id": "Centro de costo",
}


class CierreContableInformeService:
    """Genera el PDF de listado de cierres contables (acción imprimir)."""

    @classmethod
    def _logo_context(cls, request) -> dict[str, str]:
        logo_ctx = DocumentoImpresionService.get_logo_context(request)
        if logo_ctx.get("logo_base64"):
            return logo_ctx
        try:
            logo = get_logo_por_defecto()
            mime = "image/jpeg" if (logo or "").startswith("/9j/") else "image/png"
            return {"logo_base64": logo, "logo_mime_type": mime}
        except Exception:
            return {"logo_base64": "", "logo_mime_type": ""}

    @classmethod
    def _formatear_valor_filtro(cls, clave: str, valor: Any) -> str:
        texto = str(valor).strip()
        if clave.startswith("activo") or texto.lower() in ("true", "false", "1", "0"):
            low = texto.lower()
            if low in ("true", "1", "si", "sí", "yes"):
                return "Sí"
            if low in ("false", "0", "no"):
                return "No"
        return texto

    @classmethod
    def _filtros_para_mostrar(cls, request) -> list[dict[str, str]]:
        """
        Solo parámetros de filtrado presentes en la query (campos del modelo).
        Si no llega ninguno, la lista queda vacía y el bloque no se pinta.
        """
        filtros_raw, _ = _resolver_filtros_y_order_export(
            request, CierreContable, order_by="descripcion"
        )
        items: list[dict[str, str]] = []
        for clave, valor in filtros_raw.items():
            etiqueta = _ETIQUETAS_FILTRO.get(
                clave, clave.replace("_", " ").capitalize()
            )
            items.append(
                {
                    "etiqueta": etiqueta,
                    "valor": cls._formatear_valor_filtro(clave, valor),
                }
            )

        cuentas_ids = _parse_cuentas_contables_cerrar(request)
        if cuentas_ids:
            items.append(
                {
                    "etiqueta": "Cuentas a cerrar",
                    "valor": ", ".join(str(cuenta_id) for cuenta_id in cuentas_ids),
                }
            )
        return items

    @classmethod
    def _filas_desde_queryset(cls, qs: QuerySet) -> list[dict[str, Any]]:
        filas: list[dict[str, Any]] = []
        for cierre in qs.select_related("cuenta_de_cierre", "tipo_comprobante"):
            cuenta = getattr(cierre.cuenta_de_cierre, "cuenta_contable", "") or ""
            tipo = getattr(cierre.tipo_comprobante, "codigo", None) or ""
            created = cierre.created_at
            updated = cierre.updated_at
            if timezone.is_aware(created):
                created = timezone.localtime(created)
            if timezone.is_aware(updated):
                updated = timezone.localtime(updated)
            filas.append(
                {
                    "descripcion": cierre.descripcion or "",
                    "cuenta_cierre": cuenta,
                    "tipo_comprobante": tipo,
                    "activo": "Sí" if cierre.activo else "No",
                    "created_at": created.strftime("%d/%m/%Y") if created else "",
                    "updated_at": updated.strftime("%d/%m/%Y") if updated else "",
                }
            )
        return filas

    @classmethod
    def build_report_context(cls, request) -> dict[str, Any]:
        qs = queryset_cierre_contable_export_desde_request(
            request, order_by="descripcion"
        )
        filas = cls._filas_desde_queryset(qs)
        filtros_items = cls._filtros_para_mostrar(request)
        # Filas de a 2 parámetros (mismo layout que estado de resultados / balance).
        filtros_filas: list[list[dict[str, str]]] = []
        for i in range(0, len(filtros_items), 2):
            filtros_filas.append(filtros_items[i : i + 2])
        empresa = DocumentoImpresionService.get_datos_empresa(request)
        logo_ctx = cls._logo_context(request)
        return {
            "titulo_informe": "Cierres contables",
            "empresa": empresa,
            **logo_ctx,
            # Evita subtítulo de período por defecto en base_informe.
            "filtros": None,
            "filtros_filas": filtros_filas,
            "mostrar_filtros": bool(filtros_filas),
            "filas": filas,
            "sin_datos": len(filas) == 0,
            "fecha_generacion": timezone.localtime(timezone.now()),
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
            logger.exception("Error al generar PDF de cierres contables")
            raise
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        buffer = BytesIO(pdf_bytes)
        return FileResponse(
            buffer,
            as_attachment=True,
            filename=f"cierres_contables_{stamp}.pdf",
            content_type="application/pdf",
        )
