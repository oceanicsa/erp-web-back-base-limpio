"""
Vista para el Informe de Resumen de Ventas.

Este módulo expone el endpoint para generar el informe de Resumen de Ventas en PDF.

Endpoints:
    GET /api/inventario/resumen-ventas/pdf/ - Exportar a PDF
"""

import logging
from typing import Callable

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.core.renderers import INFORME_BINARIO_RENDERERS
from ewoa.inventory.services.resumen_ventas_service import (
    ResumenVentasParamsDTO,
    ResumenVentasService,
)
from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_bool_param,
    parse_int_list_param,
    parse_int_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================


def _parse_resumen_ventas_params(request) -> dict:
    """
    Extrae y parsea los parámetros del query string para Resumen de Ventas.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        dict: Diccionario con los parámetros parseados.
    """
    q = request.query_params

    return {
        # Parámetros requeridos
        "fecha_desde": parse_str_param(q, "fecha_desde"),
        "fecha_hasta": parse_str_param(q, "fecha_hasta"),
        "agrupado_por": parse_str_param(q, "agrupado_por") or "producto",
        "documento_ids": parse_int_list_param(q, "tipos_documento"),
        "option_key": parse_str_param(q, "option-key"),
        # Filtros de tercero
        "tercero_id": parse_int_param(q, "tercero"),
        "proveedor_id": parse_int_param(q, "proveedor"),
        # Filtros de producto
        "producto_id": parse_int_param(q, "producto"),
        "referencia": parse_str_param(q, "referencia"),
        "grupo_ids": parse_int_list_param(q, "grupos"),
        "subgrupo_ids": parse_int_list_param(q, "subgrupos"),
        # Filtros de documento
        "vendedor_ids": parse_int_list_param(q, "vendedores"),
        "forma_pago_ids": parse_int_list_param(q, "formas_pago"),
        "bodega_ids": parse_int_list_param(q, "bodegas"),
        # Opciones del informe
        "restar_notas_credito": parse_bool_param(q, "restar_notas_credito"),
        "incluir_impuestos": parse_bool_param(q, "incluir_impuestos", default=True),
    }


def _validar_params_requeridos(params: dict) -> tuple[bool, str]:
    """
    Valida que los parámetros requeridos estén presentes.

    Args:
        params: Diccionario con los parámetros.

    Returns:
        Tupla (es_valido, mensaje_error).
    """
    if not params["fecha_desde"]:
        return False, "El parámetro 'fecha_desde' es requerido"

    if not params["fecha_hasta"]:
        return False, "El parámetro 'fecha_hasta' es requerido"

    if not params["documento_ids"]:
        return False, "Debe seleccionar al menos un tipo de documento"

    return True, ""


def _crear_params_dto(params: dict) -> ResumenVentasParamsDTO:
    """
    Crea el DTO de parámetros para el servicio de Resumen de Ventas.

    Args:
        params: Diccionario con los parámetros parseados.

    Returns:
        ResumenVentasParamsDTO: DTO con los parámetros.
    """
    return ResumenVentasParamsDTO(
        fecha_desde=params["fecha_desde"],
        fecha_hasta=params["fecha_hasta"],
        agrupado_por=params["agrupado_por"],
        documento_ids=params["documento_ids"],
        tercero_id=params["tercero_id"],
        producto_id=params["producto_id"],
        proveedor_id=params["proveedor_id"],
        referencia=params["referencia"],
        vendedor_ids=params["vendedor_ids"],
        forma_pago_ids=params["forma_pago_ids"],
        grupo_ids=params["grupo_ids"],
        subgrupo_ids=params["subgrupo_ids"],
        bodega_ids=params["bodega_ids"],
        restar_notas_credito=params["restar_notas_credito"],
        incluir_impuestos=params["incluir_impuestos"],
        option_key=params["option_key"] or "",
    )


def _validar_y_preparar_params(request) -> tuple:
    """
    Valida y prepara los parámetros de la petición.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        Tupla (params_dto, response_error).
        - Si todo OK: (params_dto, None)
        - Si error: (None, Response con error)
    """
    params = _parse_resumen_ventas_params(request)

    # Validar parámetros requeridos
    es_valido, error_msg = _validar_params_requeridos(params)
    if not es_valido:
        return None, Response(
            {"error": error_msg},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Validar rango de fechas
    try:
        validar_rango_fechas(params["fecha_desde"], params["fecha_hasta"])
    except ValueError as e:
        return None, Response(
            {
                "error": str(e),
                "message": str(e),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Crear DTO
    params_dto = _crear_params_dto(params)
    return params_dto, None


def _ejecutar_accion_informe(
    request,
    accion: Callable,
    tipo_reporte: str,
) -> Response:
    """
    Ejecuta una acción del servicio de informes con manejo de errores centralizado.

    Args:
        request: Request HTTP de Django REST Framework.
        accion: Función del servicio a ejecutar (recibe request y params_dto).
        tipo_reporte: Tipo de reporte para los mensajes de log ('PDF').

    Returns:
        Response: Respuesta de la acción o error.
    """
    try:
        # Validar y preparar parámetros
        params_dto, error_response = _validar_y_preparar_params(request)
        if error_response:
            return error_response

        # Ejecutar acción
        return accion(request=request, params=params_dto)

    except ValueError as e:
        logger.warning(
            "Error de validación en Resumen de Ventas %s: %s", tipo_reporte, e
        )
        return Response(
            {"error": str(e)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except Exception as e:
        logger.exception("Error generando Resumen de Ventas %s: %s", tipo_reporte, e)
        return Response(
            {"error": "Error interno al generar el reporte"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


# =============================================================================
# VIEWSET
# =============================================================================


class ResumenVentasViewSet(viewsets.GenericViewSet):
    """
    ViewSet para generar el Informe de Resumen de Ventas.

    Endpoints disponibles:
        - GET /api/inventario/resumen-ventas/pdf/ - Exportar a PDF

    Permisos:
        Requiere el permiso 'inventory.view_documento'.

    Query Parameters:
        Requeridos:
            fecha_desde (str): Fecha inicial en formato YYYY-MM-DD. **Requerido**.
            fecha_hasta (str): Fecha final en formato YYYY-MM-DD. **Requerido**.
            tipos_documento (str): IDs de tipos de documento separados por coma. **Requerido**.

        Opcionales:
            agrupado_por (str): Tipo de agrupación. Default: 'producto'.
                Valores: almacen_producto, producto, grupo, subgrupo,
                         medios_publicitarios,
                         bodega_grupo, vendedor_producto, producto_fecha,
                         tarifa_iva_producto, tipo_bodega_um, proveedor,
                         tipo_documento, cliente_producto, informe_fiscal.
            tercero (int): ID del cliente.
            producto (int): ID del producto.
            proveedor (int): ID del proveedor.
            referencia (str): Texto de referencia.
            vendedores (str): IDs de vendedores separados por coma.
            formas_pago (str): IDs de formas de pago separados por coma.
            grupos (str): IDs de grupos separados por coma.
            subgrupos (str): IDs de subgrupos separados por coma.
            bodegas (str): IDs de bodegas separados por coma.
            restar_notas_credito (bool): Si restar notas crédito de los totales.
            incluir_impuestos (bool): Si incluir impuestos en los valores. Default: true.
            option-key (str): Identificador de la opción del front (para estadísticas).

    Responses:
        200: Informe generado exitosamente.
        400: Error de validación (parámetro faltante o inválido).
        403: Usuario sin permiso para generar el informe.
        500: Error interno del servidor.
    """

    permission_classes = [DjangoModelPermissions]

    def get_queryset(self):
        """
        Retorna un queryset vacío para satisfacer DjangoModelPermissions.

        Este ViewSet no opera directamente sobre un modelo, pero necesita
        un queryset para que DjangoModelPermissions funcione correctamente.
        """
        from ewoa.inventory.models import Documento

        return Documento.objects.none()

    @action(
        detail=False,
        methods=["get"],
        url_path="pdf",
        url_name="pdf",
        renderer_classes=INFORME_BINARIO_RENDERERS,
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def pdf(self, request):
        """
        Genera y retorna el PDF del Resumen de Ventas.

        Returns:
            FileResponse: Archivo PDF con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        return _ejecutar_accion_informe(
            request,
            ResumenVentasService.exportar_pdf,
            "PDF",
        )

    @action(
        detail=False,
        methods=["get"],
        url_path="excel",
        url_name="excel",
        renderer_classes=INFORME_BINARIO_RENDERERS,
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def excel(self, request):
        """
        Genera y retorna el Excel del Resumen de Ventas.

        Returns:
            HttpResponse: Archivo Excel con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        from ewoa.inventory.services.resumen_ventas_excel_service import (
            ResumenVentasExcelService,
        )

        return _ejecutar_accion_informe(
            request,
            ResumenVentasExcelService.generar_excel,
            "Excel",
        )
