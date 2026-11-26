"""
PDF de comanda POS (tirilla 80mm) para impresión manual cuando no hay PrintNode.
"""

from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from typing import Any

from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.pos.errors.errores_documento_comanda import DocumentoComandaValidacionError
from ewoa.pos.models.kds import PosKdsSeccion
from ewoa.pos.services.comanda_impresion_cabecera_service import (
    ComandaImpresionCabeceraService,
)
from ewoa.pos.services.comanda_impresion_incremental_service import (
    ComandaImpresionIncrementalService,
    ItemComandaImpresion,
)
from ewoa.pos.services.comanda_impresion_preparacion_service import (
    ComandaImpresionPreparacionService,
)


class DocumentoComandaPdfService:
    """
    Genera comanda POS en PDF agrupada por sección KDS (misma lógica que PrintNode).
    """

    @classmethod
    def generar_pdf(  # pylint: disable=too-many-locals
        cls,
        user,
        documento_id: int,
        *,
        mesa_nombre_override: str | None = None,
    ) -> FileResponse:
        documento, resolucion = ComandaImpresionPreparacionService.preparar_impresion(
            user,
            documento_id,
            codigo_sin_items="POS_COMANDA_PDF_001",
        )
        lineas_impresion = resolucion.lineas

        buckets, general, _omitidos = (
            ComandaImpresionIncrementalService.agrupar_items_por_seccion_kds(
                lineas_impresion
            )
        )

        cabecera_mesa = ComandaImpresionCabeceraService.resolver(
            documento,
            mesa_nombre_override=mesa_nombre_override,
        )
        lineas_extra_cabecera = 1 if cabecera_mesa.seccion_restaurante else 0

        secciones_payload: list[dict[str, Any]] = []
        secciones_por_id = PosKdsSeccion.objects.in_bulk(buckets.keys())

        for seccion_id, seccion_lineas in buckets.items():
            seccion = secciones_por_id.get(seccion_id)
            titulo = f"Pedido {seccion.descripcion}" if seccion else "Pedido cocina"
            lineas = cls._lineas_desde_items(seccion_lineas)
            secciones_payload.append(
                {
                    "titulo": titulo,
                    "lineas": lineas,
                    "alto_mm": cls._alto_ticket_mm(
                        lineas,
                        lineas_extra_cabecera=lineas_extra_cabecera,
                    ),
                }
            )

        if general:
            lineas = cls._lineas_desde_items(general)
            secciones_payload.append(
                {
                    "titulo": "Pedido general",
                    "lineas": lineas,
                    "alto_mm": cls._alto_ticket_mm(
                        lineas,
                        lineas_extra_cabecera=lineas_extra_cabecera,
                    ),
                }
            )

        if not secciones_payload:
            raise DocumentoComandaValidacionError(
                detail={
                    "message": "No hay ítems para generar la comanda",
                    "errors": [
                        {
                            "code": "POS_COMANDA_PDF_002",
                            "message": "El documento no tiene productos comendables",
                            "field": "documento",
                        }
                    ],
                }
            )

        if not resolucion.es_reimpresion_ultimo_lote:
            ComandaImpresionIncrementalService.registrar_lote_impreso(
                documento_id,
                lineas_impresion,
            )

        doc_ref = (
            f"{documento.tipo_de_documento.codigo} "
            f"{documento.prefijo}-{documento.numero_documento}"
        )
        impreso_en = timezone.localtime(timezone.now()).strftime("%d/%m/%Y %H:%M")

        ancho_impresora_pos_mm = (
            DocumentoImpresionService.contexto_tirilla_pos_altura_lineas(
                lineas_estimadas=1,
                alto_min_mm=90,
                colchon_mm=16.0,
            )
        )
        ancho_impresion_util_mm = ancho_impresora_pos_mm["ancho_impresion_util_mm"]
        # pylint: disable=protected-access
        comanda_tipografia = DocumentoImpresionService._tipografia_comanda_pos(
            ancho_impresion_util_mm
        )

        context = {
            "cabecera": {
                "mesa": cabecera_mesa.mesa,
                "seccion_restaurante": cabecera_mesa.seccion_restaurante,
                "documento_ref": doc_ref,
                "impreso_en": impreso_en,
            },
            "secciones": secciones_payload,
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm["ancho_impresora_pos_mm"],
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "comanda_tipografia": comanda_tipografia,
        }

        html_string = render_to_string("pdf_templates/comanda_pos_80mm.html", context)
        pdf_bytes = HTML(string=html_string).write_pdf()

        numero = f"{documento.prefijo}-{documento.numero_documento}"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="comanda_{numero}.pdf"'
        return response

    @staticmethod
    def _alto_ticket_mm(
        lineas: list[dict[str, Any]],
        *,
        lineas_extra_cabecera: int = 0,
    ) -> int:
        obs_extra = sum(1 for linea in lineas if linea.get("observacion"))
        lineas_estimadas = 8 + len(lineas) + obs_extra + lineas_extra_cabecera
        return DocumentoImpresionService.contexto_tirilla_pos_altura_lineas(
            lineas_estimadas=lineas_estimadas,
            alto_min_mm=110,
            colchon_mm=24.0,
        )["alto_tirilla_pos_mm"]

    @staticmethod
    def _lineas_desde_items(
        lineas: list[ItemComandaImpresion],
    ) -> list[dict[str, Any]]:
        resultado: list[dict[str, Any]] = []
        for linea in lineas:
            di = linea.item
            cantidad = linea.cantidad
            if not isinstance(cantidad, Decimal):
                cantidad = Decimal(str(cantidad))
            s = format(cantidad, "f")
            if "." in s:
                s = s.rstrip("0").rstrip(".")
            resultado.append(
                {
                    "cantidad": s or "0",
                    "nombre": (di.producto.descripcion if di.producto else "—"),
                    "observacion": (di.observaciones or "").strip() or None,
                }
            )
        return resultado
