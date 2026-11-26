"""
Vista para el informe de Kardex Consolidado.

Este módulo expone los endpoints para exportar el Kardex Consolidado a PDF y Excel.
El Kardex Consolidado muestra los movimientos de inventario de MÚLTIPLES
productos, organizados por bodega, para un rango de fechas específico.

Endpoints:
    GET /api/inventario/kardex-consolidado-export/pdf/
    GET /api/inventario/kardex-consolidado-export/excel/
"""

import logging

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.inventory.services.kardex_consolidado_excel_service import (
    KardexConsolidadoExcelService,
)
from ewoa.inventory.services.kardex_consolidado_service import KardexConsolidadoService
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_bool_param,
    parse_bodegas_ids_param,
    parse_int_list_param,
    parse_int_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================


def _parse_kardex_consolidado_params(request) -> dict:
    """
    Extrae y parsea los parámetros del query string para el Kardex Consolidado.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        dict: Diccionario con los parámetros parseados:
            - fecha_desde: Fecha inicial (YYYY-MM-DD)
            - fecha_hasta: Fecha final (YYYY-MM-DD)
            - bodegas_ids: Lista de IDs de bodegas (requerido)
            - producto_id: ID de producto específico (opcional)
            - grupos_ids: Lista de IDs de grupos
            - subgrupos_ids: Lista de IDs de subgrupos
            - tipos_inventarios_ids: Lista de IDs de tipos de inventario
            - tipos_documento_ids: Lista de IDs de tipos de documento
            - unidades_medida_ids: Lista de IDs de unidades de medida
            - referencia: Texto de referencia para filtrar
            - incluir_sin_existencias: Incluir productos sin existencias
    """
    q = request.query_params

    return {
        "fecha_desde": parse_str_param(q, "fecha_desde"),
        "fecha_hasta": parse_str_param(q, "fecha_hasta"),
        "bodegas_ids": parse_bodegas_ids_param(q),
        "producto_id": parse_int_param(q, "producto_id"),
        "grupos_ids": parse_int_list_param(q, "grupo_ids"),
        "subgrupos_ids": parse_int_list_param(q, "subgrupo_ids"),
        "tipos_inventarios_ids": parse_int_list_param(q, "tipo_inventario_ids"),
        "tipos_documento_ids": parse_int_list_param(q, "tipo_documento_ids"),
        "unidades_medida_ids": parse_int_list_param(q, "unidad_medida_ids"),
        "referencia": parse_str_param(q, "referencia", ""),
        "incluir_sin_existencias": parse_bool_param(q, "incluir_sin_existencias"),
    }


# =============================================================================
# VIEWSET
# =============================================================================


class KardexConsolidadoExportPdfView(viewsets.GenericViewSet):
    """
    ViewSet para exportar el Kardex Consolidado a PDF y Excel.

    El Kardex Consolidado permite visualizar los movimientos de inventario
    de múltiples productos en un rango de fechas, organizados por bodega.
    Incluye:
    - Saldo inicial y final por producto/bodega
    - Totales de entradas y salidas por producto
    - Resumen consolidado por bodega
    - Gráfico de distribución (Entradas vs Salidas)

    Permisos:
        Requiere el permiso 'inventory.view_producto'.

    Query Parameters:
        fecha_desde (str): Fecha inicial en formato YYYY-MM-DD. **Requerido**.
        fecha_hasta (str): Fecha final en formato YYYY-MM-DD. **Requerido**.
        bodega_ids (str): IDs de bodegas separados por coma. **Requerido**.
        producto_id (int): ID de producto específico (opcional).
        grupo_ids (str): IDs de grupos separados por coma.
        subgrupo_ids (str): IDs de subgrupos separados por coma.
        tipo_inventario_ids (str): IDs de tipos de inventario separados por coma.
        tipo_documento_ids (str): IDs de tipos de documento separados por coma.
        unidad_medida_ids (str): IDs de unidades de medida separados por coma.
        referencia (str): Texto de referencia para filtrar productos.
        incluir_sin_existencias (bool): true/false para incluir productos sin stock.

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
        Genera y retorna el PDF del Kardex Consolidado.

        Returns:
            FileResponse: Archivo PDF con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_kardex_consolidado_params(request)

            # Validar parámetros requeridos
            if not params["fecha_desde"]:
                return Response(
                    {"error": "El parámetro 'fecha_desde' es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not params["fecha_hasta"]:
                return Response(
                    {"error": "El parámetro 'fecha_hasta' es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not params["bodegas_ids"]:
                return Response(
                    {"error": "Debe seleccionar al menos una bodega"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Crear DTO con parámetros de entrada
            from ewoa.inventory.services.kardex_consolidado_service import (
                KardexConsolidadoParamsDTO,
            )

            params_dto = KardexConsolidadoParamsDTO(
                fecha_desde=params["fecha_desde"],
                fecha_hasta=params["fecha_hasta"],
                bodegas_ids=params["bodegas_ids"],
                producto_id=params["producto_id"],
                grupos_ids=params["grupos_ids"],
                subgrupos_ids=params["subgrupos_ids"],
                tipos_inventarios_ids=params["tipos_inventarios_ids"],
                tipos_documento_ids=params["tipos_documento_ids"],
                unidades_medida_ids=params["unidades_medida_ids"],
                referencia=params["referencia"],
                incluir_sin_existencias=params["incluir_sin_existencias"],
            )

            # Delegar generación del PDF al servicio
            return KardexConsolidadoService.export_kardex_consolidado_pdf(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Kardex Consolidado: %s", e)
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Kardex Consolidado PDF: %s", e)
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
        Genera y retorna el Excel del Kardex Consolidado.

        Returns:
            HttpResponse: Archivo Excel con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_kardex_consolidado_params(request)

            # Validar parámetros requeridos
            if not params["fecha_desde"]:
                return Response(
                    {"error": "El parámetro 'fecha_desde' es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not params["fecha_hasta"]:
                return Response(
                    {"error": "El parámetro 'fecha_hasta' es requerido"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not params["bodegas_ids"]:
                return Response(
                    {"error": "Debe seleccionar al menos una bodega"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Crear DTO con parámetros de entrada
            from ewoa.inventory.services.kardex_consolidado_service import (
                KardexConsolidadoParamsDTO,
            )

            params_dto = KardexConsolidadoParamsDTO(
                fecha_desde=params["fecha_desde"],
                fecha_hasta=params["fecha_hasta"],
                bodegas_ids=params["bodegas_ids"],
                producto_id=params["producto_id"],
                grupos_ids=params["grupos_ids"],
                subgrupos_ids=params["subgrupos_ids"],
                tipos_inventarios_ids=params["tipos_inventarios_ids"],
                tipos_documento_ids=params["tipos_documento_ids"],
                unidades_medida_ids=params["unidades_medida_ids"],
                referencia=params["referencia"],
                incluir_sin_existencias=params["incluir_sin_existencias"],
            )

            # Delegar generación del Excel al servicio
            return KardexConsolidadoExcelService.export_kardex_consolidado_excel(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Kardex Consolidado Excel: %s", e)
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Kardex Consolidado Excel: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte Excel"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
