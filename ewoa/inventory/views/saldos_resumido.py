"""
Views para el informe de Saldos Resumidos.

Endpoints:
    GET /api/inventario/saldos-resumido-export/pdf
    GET /api/inventario/saldos-resumido-export/excel
"""

import logging

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.inventory.models.productos import Producto
from ewoa.inventory.services.saldos_resumido_excel_service import (
    SaldosResumidoExcelService,
)
from ewoa.inventory.services.saldos_resumido_service import (
    SaldosResumidoParamsDTO,
    SaldosResumidoService,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_bodegas_ids_param,
    parse_int_list_param,
    parse_int_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)


def _parse_saldos_resumido_params(request) -> dict:
    """
    Parsea los query params del request para Saldos Resumidos.

    Returns:
        Diccionario con todos los parámetros parseados y tipados.
    """
    query = request.query_params

    return {
        # Periodo Desde (requerido)
        "periodo_anio": parse_int_param(query, "periodo_anio"),
        "periodo_mes": parse_int_param(query, "periodo_mes"),
        # Periodo Hasta (opcional, por defecto igual al periodo desde)
        "periodo_hasta_anio": parse_int_param(query, "periodo_hasta_anio"),
        "periodo_hasta_mes": parse_int_param(query, "periodo_hasta_mes"),
        # Bodegas (requerido)
        "bodegas_ids": parse_bodegas_ids_param(query),
        # Filtros opcionales de producto
        "producto_id": parse_int_param(query, "producto_id"),
        "referencia": parse_str_param(query, "referencia"),
        "grupo_ids": parse_int_list_param(query, "grupo_ids"),
        "subgrupo_ids": parse_int_list_param(query, "subgrupo_ids"),
        "tipo_inventario_ids": parse_int_list_param(query, "tipo_inventario_ids"),
        "unidad_medida_ids": parse_int_list_param(query, "unidad_medida_ids"),
    }


def _build_error_response(campo: str, code: str, message: str, http_status):
    """
    Construye una respuesta de error estructurada.

    Args:
        campo: Nombre del campo con error.
        code: Código de error interno.
        message: Mensaje descriptivo del error.
        http_status: Código HTTP de respuesta.

    Returns:
        Response con estructura de error.
    """
    return Response(
        {"campo": campo, "code": code, "message": message},
        status=http_status,
    )


def _validate_and_build_dto(params: dict) -> tuple:
    """
    Valida parámetros requeridos y construye el DTO para Saldos Resumidos.

    Args:
        params: Diccionario de parámetros parseados.

    Returns:
        Tupla (params_dto, error_response).
        - Si error_response es None, params_dto contiene el DTO válido.
        - Si error_response no es None, contiene la respuesta de error HTTP.

    Raises:
        ValueError: Si hay errores de validación.
    """
    # --- Validar parámetros requeridos ---
    if not params["periodo_anio"]:
        return None, _build_error_response(
            "periodo_anio",
            "SALRES_006",
            "El parámetro 'periodo_anio' es requerido",
            status.HTTP_400_BAD_REQUEST,
        )

    if not params["periodo_mes"]:
        return None, _build_error_response(
            "periodo_mes",
            "SALRES_006",
            "El parámetro 'periodo_mes' es requerido",
            status.HTTP_400_BAD_REQUEST,
        )

    if not 1 <= params["periodo_mes"] <= 12:
        return None, _build_error_response(
            "periodo_mes",
            "SALRES_006",
            "El mes debe estar entre 1 y 12",
            status.HTTP_400_BAD_REQUEST,
        )

    if not params["bodegas_ids"]:
        return None, _build_error_response(
            "bodega_ids",
            "SALRES_006",
            "Debe seleccionar al menos una bodega",
            status.HTTP_400_BAD_REQUEST,
        )

    # Crear DTO con parámetros de entrada
    params_dto = SaldosResumidoParamsDTO(
        periodo_anio=params["periodo_anio"],
        periodo_mes=params["periodo_mes"],
        bodegas_ids=params["bodegas_ids"],
        periodo_hasta_anio=params["periodo_hasta_anio"],
        periodo_hasta_mes=params["periodo_hasta_mes"],
        producto_id=params["producto_id"],
        referencia=params["referencia"],
        grupo_ids=params["grupo_ids"],
        subgrupo_ids=params["subgrupo_ids"],
        tipo_inventario_ids=params["tipo_inventario_ids"],
        unidad_medida_ids=params["unidad_medida_ids"],
    )

    return params_dto, None


class SaldosResumidoExportPdfView(viewsets.GenericViewSet):
    """
    Endpoint para exportar el informe de Saldos Resumidos a PDF y Excel.

    GET /api/inventario/saldos-resumido-export/pdf
    GET /api/inventario/saldos-resumido-export/excel

    Query params requeridos:
        - periodo_anio: Año del periodo (ej: 2026)
        - periodo_mes: Mes del periodo (1-12)
        - bodega_ids: IDs de bodegas separados por coma

    Query params opcionales:
        - periodo_hasta_anio, periodo_hasta_mes: Rango de periodos
        - producto_id: ID del producto específico
        - referencia: Texto de referencia para filtrar
        - grupo_ids, subgrupo_ids, tipo_inventario_ids, unidad_medida_ids: Filtros por IDs
    """

    queryset = Producto.objects.none()
    permission_classes = [DjangoModelPermissions]

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def pdf(self, request):
        """Genera y retorna el PDF del informe de Saldos Resumidos."""
        try:
            params = _parse_saldos_resumido_params(request)

            params_dto, error_response = _validate_and_build_dto(params)
            if error_response:
                return error_response

            # --- Generar PDF ---
            return SaldosResumidoService.export_saldos_resumido_pdf(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Saldos Resumidos: %s", e)
            return _build_error_response(
                "validacion",
                "SALRES_006",
                str(e),
                status.HTTP_400_BAD_REQUEST,
            )
        except PermissionError as e:
            logger.warning("Permiso denegado en Saldos Resumidos: %s", e)
            return _build_error_response(
                "permiso",
                "SALRES_001",
                "No tiene permiso para generar informes de saldos resumidos",
                status.HTTP_403_FORBIDDEN,
            )
        except Exception as e:
            logger.exception("Error inesperado en Saldos Resumidos: %s", e)
            return _build_error_response(
                "error",
                "SALRES_500",
                "Error interno al generar el reporte",
                status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def excel(self, request):
        """Genera y retorna el Excel del informe de Saldos Resumidos."""
        try:
            params = _parse_saldos_resumido_params(request)

            params_dto, error_response = _validate_and_build_dto(params)
            if error_response:
                return error_response

            # --- Generar Excel ---
            return SaldosResumidoExcelService.export_saldos_resumido_excel(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Saldos Resumidos Excel: %s", e)
            return _build_error_response(
                "validacion",
                "SALRES_006",
                str(e),
                status.HTTP_400_BAD_REQUEST,
            )
        except PermissionError as e:
            logger.warning("Permiso denegado en Saldos Resumidos Excel: %s", e)
            return _build_error_response(
                "permiso",
                "SALRES_001",
                "No tiene permiso para generar informes de saldos resumidos",
                status.HTTP_403_FORBIDDEN,
            )
        except Exception as e:
            logger.exception("Error inesperado en Saldos Resumidos Excel: %s", e)
            return _build_error_response(
                "error",
                "SALRES_500",
                "Error interno al generar el reporte",
                status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
