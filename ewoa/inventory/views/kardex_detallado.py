"""
Vista para el informe de Kardex Detallado.

Este módulo expone los endpoints para exportar el Kardex Detallado a PDF y Excel.
El Kardex Detallado muestra los movimientos de inventario de UN producto
específico, desglosados por periodo (año/mes).

Endpoints:
    GET /api/inventario/kardex-detallado-export/pdf/
    GET /api/inventario/kardex-detallado-export/excel/
"""

import logging

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.inventory.services.kardex_detallado_excel_service import (
    KardexDetalladoExcelService,
)
from ewoa.inventory.services.kardex_detallado_service import (
    KardexDetalladoParamsDTO,
    KardexDetalladoService,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import parse_int_list_param, parse_int_param

logger = logging.getLogger(__name__)


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================


def _parse_kardex_params(request) -> dict:
    """
    Extrae y parsea los parámetros del query string para el Kardex Detallado.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        dict: Diccionario con los parámetros parseados:
            - producto_id: ID del producto (requerido)
            - tipos_documento_ids: Lista de IDs de tipos de documento
            - bodegas_ids: Lista de IDs de bodegas
            - periodo_desde: Dict con {anio, mes} del periodo inicial
            - periodo_hasta: Dict con {anio, mes} del periodo final
    """
    query = request.query_params

    return {
        "producto_id": parse_int_param(query, "producto"),
        "tipos_documento_ids": parse_int_list_param(query, "tipos_documento"),
        "bodegas_ids": parse_int_list_param(query, "bodegas"),
        "periodo_desde": {
            "anio": parse_int_param(query, "periodo_desde[anio]"),
            "mes": parse_int_param(query, "periodo_desde[mes]"),
        },
        "periodo_hasta": {
            "anio": parse_int_param(query, "periodo_hasta[anio]"),
            "mes": parse_int_param(query, "periodo_hasta[mes]"),
        },
    }


# =============================================================================
# VIEWSET
# =============================================================================


class KardexDetalladoExportPdfView(viewsets.GenericViewSet):
    """
    ViewSet para exportar el Kardex Detallado a PDF y Excel.

    El Kardex Detallado permite visualizar todos los movimientos de inventario
    de un producto específico, agrupados por periodo mensual, mostrando:
    - Saldo inicial y final por periodo
    - Entradas y salidas con detalle de documento
    - Distribución por bodega (si aplica)

    Permisos:
        Requiere el permiso 'inventory.view_producto'.

    Query Parameters:
        producto (int): ID del producto a consultar. **Requerido**.
        tipos_documento (str): IDs separados por coma de tipos de documento.
        bodegas (str): IDs separados por coma de bodegas a incluir.
        periodo_desde[anio] (int): Año del periodo inicial.
        periodo_desde[mes] (int): Mes del periodo inicial (1-12).
        periodo_hasta[anio] (int): Año del periodo final.
        periodo_hasta[mes] (int): Mes del periodo final (1-12).

    Responses:
        200: PDF/Excel generado exitosamente.
        400: Error de validación (parámetro faltante o inválido).
        500: Error interno del servidor.
    """

    permission_classes = [DjangoModelPermissions]

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def pdf(self, request):
        """
        Genera y retorna el PDF del Kardex Detallado.

        Returns:
            FileResponse: Archivo PDF con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_kardex_params(request)

            # Validar parámetro requerido
            if not params["producto_id"]:
                return Response(
                    {"error": "El parámetro 'producto' es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Crear DTO con parámetros de entrada
            params_dto = KardexDetalladoParamsDTO(
                producto_id=params["producto_id"],
                periodo_desde=params["periodo_desde"],
                periodo_hasta=params["periodo_hasta"],
                bodegas_ids=params["bodegas_ids"],
                tipos_documento_ids=params["tipos_documento_ids"],
            )

            # Delegar generación del PDF al servicio
            return KardexDetalladoService.export_kardex_detallado_pdf(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Kardex Detallado: %s", e)
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Kardex Detallado PDF: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def excel(self, request):
        """
        Genera y retorna el Excel del Kardex Detallado.

        Returns:
            HttpResponse: Archivo Excel con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_kardex_params(request)

            # Validar parámetro requerido
            if not params["producto_id"]:
                return Response(
                    {"error": "El parámetro 'producto' es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Crear DTO con parámetros de entrada
            params_dto = KardexDetalladoParamsDTO(
                producto_id=params["producto_id"],
                periodo_desde=params["periodo_desde"],
                periodo_hasta=params["periodo_hasta"],
                bodegas_ids=params["bodegas_ids"],
                tipos_documento_ids=params["tipos_documento_ids"],
            )

            # Delegar generación del Excel al servicio
            return KardexDetalladoExcelService.export_kardex_detallado_excel(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Kardex Detallado Excel: %s", e)
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Kardex Detallado Excel: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte Excel"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
