"""
Carga de documento y líneas compartida entre comanda PDF y PrintNode.
"""

from __future__ import annotations

from ewoa.inventory.models.documentos import Documento
from ewoa.pos.errors.errores_documento_comanda import (
    DocumentoComandaNotFoundError,
    DocumentoComandaPermissionError,
    DocumentoComandaValidacionError,
)
from ewoa.pos.services.comanda_impresion_incremental_service import (
    ComandaImpresionIncrementalService,
    ResolucionComandaImpresion,
)
from ewoa.pos.services.documento_comanda_services import PERM_VIEW_DOCUMENTO


class ComandaImpresionPreparacionService:
    @staticmethod
    def validar_permisos(user) -> None:
        if not user.is_authenticated:
            raise DocumentoComandaPermissionError()
        if not user.has_perm(PERM_VIEW_DOCUMENTO):
            raise DocumentoComandaPermissionError()

    @staticmethod
    def cargar_documento(documento_id: int) -> Documento:
        try:
            return Documento.objects.select_related(
                "tipo_de_documento",
                "mesa",
                "mesa__seccion_bodega",
            ).get(pk=documento_id)
        except Documento.DoesNotExist as exc:
            raise DocumentoComandaNotFoundError() from exc

    @classmethod
    def preparar_impresion(
        cls,
        user,
        documento_id: int,
        *,
        codigo_sin_items: str,
    ) -> tuple[Documento, ResolucionComandaImpresion]:
        cls.validar_permisos(user)
        documento = cls.cargar_documento(documento_id)
        resolucion = ComandaImpresionIncrementalService.resolver_items_para_impresion(
            documento_id
        )
        if not resolucion.lineas:
            raise DocumentoComandaValidacionError(
                detail={
                    "message": "El documento no tiene ítems para imprimir",
                    "errors": [
                        {
                            "code": codigo_sin_items,
                            "message": "No hay líneas en el documento",
                            "field": "documento",
                        }
                    ],
                }
            )
        return documento, resolucion
