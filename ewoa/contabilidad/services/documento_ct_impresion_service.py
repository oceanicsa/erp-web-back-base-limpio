"""Impresión PDF de un documento contable individual (nota contable)."""

from __future__ import annotations

import logging
from io import BytesIO
from typing import Any

from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)

logger = logging.getLogger(__name__)


class DocumentoCtImpresionService:
    @staticmethod
    def _validar_permiso(user) -> None:
        if user is None or not user.has_perm("contabilidad.view_documentoct"):
            raise DocumentoCtPermissionError(action="consultar")

    @staticmethod
    def _obtener_documento(documento_id: int) -> DocumentoCt:
        documento = (
            DocumentoCt.objects.select_related(
                "tipo_comprobante",
                "tercero",
                "usuario",
            )
            .filter(pk=documento_id)
            .first()
        )
        if documento is None:
            raise DocumentoCtNoEncontradoError()
        return documento

    @staticmethod
    def _items_contexto(documento: DocumentoCt) -> list[dict[str, Any]]:
        if documento.anulado:
            queryset = documento.items_anulados.select_related(
                "cuenta_contable",
                "tercero",
                "centro_costo",
            ).order_by("numero_item")
        else:
            queryset = documento.items.select_related(
                "cuenta_contable",
                "tercero",
                "centro_costo",
            ).order_by("numero_item")

        filas: list[dict[str, Any]] = []
        for item in queryset:
            es_debito = item.debito_credito == DebitoCreditoChoices.DEBITO
            filas.append(
                {
                    "numero_item": item.numero_item,
                    "cuenta_codigo": item.cuenta_contable.cuenta_contable,
                    "cuenta_desc": item.cuenta_contable.descripcion,
                    "tercero_identificacion": (
                        getattr(item.tercero, "identificacion", "")
                        if item.tercero_id
                        else ""
                    ),
                    "tercero_desc": (
                        getattr(item.tercero, "descripcion", "")
                        if item.tercero_id
                        else ""
                    ),
                    "centro_costo_desc": (
                        getattr(item.centro_costo, "descripcion", "")
                        if item.centro_costo_id
                        else ""
                    ),
                    "debito": item.valor_movimiento if es_debito else None,
                    "credito": item.valor_movimiento if not es_debito else None,
                    "observaciones": item.observaciones or "",
                }
            )
        return filas

    @classmethod
    def _contexto_pdf(cls, request, documento: DocumentoCt) -> dict[str, Any]:
        tipo = documento.tipo_comprobante
        numero_visible = f"{documento.prefijo}-{documento.numero_documento}"
        titulo = getattr(tipo, "descripcion", None) or "Nota contable"
        return {
            "empresa": DocumentoImpresionService.get_datos_empresa(request),
            "logo_base64": DocumentoImpresionService.get_logo(request),
            "fecha_generacion": timezone.localtime(timezone.now()),
            "documento": documento,
            "titulo_documento_pdf": titulo,
            "numero_visible": numero_visible,
            "tercero_nit": (
                getattr(documento.tercero, "identificacion", "")
                if documento.tercero_id
                else ""
            ),
            "tercero_desc": (
                getattr(documento.tercero, "descripcion", "")
                if documento.tercero_id
                else ""
            ),
            "items": cls._items_contexto(documento),
            "total_debitos": documento.total_debitos,
            "total_creditos": documento.total_creditos,
            "anulado": documento.anulado,
        }

    @classmethod
    def generar_pdf_bytes(cls, request, documento: DocumentoCt) -> bytes:
        contexto = cls._contexto_pdf(request, documento)
        html = render_to_string(
            "pdf_templates/nota_contable_formato_carta.html",
            contexto,
        )
        return HTML(string=html).write_pdf()

    @classmethod
    def imprimir_documento(cls, user, request, documento_id: int) -> FileResponse:
        cls._validar_permiso(user)
        documento = cls._obtener_documento(documento_id)
        try:
            pdf_bytes = cls.generar_pdf_bytes(request, documento)
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "Error al generar PDF del documento contable.",
                extra={"documento_id": documento_id},
            )
            raise DocumentoCtNoEncontradoError() from exc

        numero = f"{documento.prefijo}_{documento.numero_documento}"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="nota_contable_{numero}.pdf"'
        )
        return response
