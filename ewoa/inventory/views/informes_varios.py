"""
Vista para informes de Inventario.

Este módulo expone los endpoints para generar informes de documentos de inventario.

Endpoints:
    GET /api/inventario/informe/informes-varios/ - Informes Varios (Totalizado/Detallado) - PDF
    GET /api/inventario/informe/informes-varios/excel/ - Informes Varios (Totalizado/Detallado) - Excel
"""

import logging

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.inventory.models import Documento
from ewoa.inventory.services.informes_varios_excel_service import (
    InformesVariosExcelService,
)
from ewoa.inventory.services.informes_varios_service import (
    InformesVariosParamsDTO,
    InformesVariosService,
)
from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_int_list_param,
    parse_int_param,
    parse_str_list_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)


# =============================================================================
# HELPERS DE ERRORES - Patrón estandarizado
# =============================================================================


def _build_error_response(
    code: str,
    message: str,
    field: str = "general",
    status_code: int = status.HTTP_400_BAD_REQUEST,
) -> Response:
    """
    Construye una respuesta de error con el formato estandarizado.

    Args:
        code: Código único del error (ej: "INF_001").
        message: Mensaje descriptivo del error.
        field: Campo relacionado con el error.
        status_code: Código de estado HTTP.

    Returns:
        Response: Respuesta HTTP con el formato de error estandarizado.
    """
    return Response(
        {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": message,
                    "field": field,
                }
            ],
        },
        status=status_code,
    )


def _error_parametro_requerido(campo: str, codigo: str = "INF_001") -> Response:
    """Error cuando falta un parámetro requerido."""
    return _build_error_response(
        code=codigo,
        message=f"El parámetro '{campo}' es requerido",
        field=campo,
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def _error_parametro_invalido(
    campo: str, mensaje: str, codigo: str = "INF_002"
) -> Response:
    """Error cuando un parámetro tiene un valor inválido."""
    return _build_error_response(
        code=codigo,
        message=mensaje,
        field=campo,
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def _error_rango_fechas(mensaje: str) -> Response:
    """Error en validación de rango de fechas."""
    return _build_error_response(
        code="INF_003",
        message=mensaje,
        field="fecha_desde,fecha_hasta",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def _error_rango_numeros() -> Response:
    """Error cuando el rango de números es inválido."""
    return _build_error_response(
        code="INF_004",
        message="El número final debe ser mayor o igual al número inicial",
        field="numero_desde,numero_hasta",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def _error_interno(detalle: str = None) -> Response:
    """Error interno del servidor."""
    return _build_error_response(
        code="INF_500",
        message="Error interno al generar el reporte",
        field="general",
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================


def _parse_informes_varios_params(request) -> dict:
    """
    Extrae y parsea los parámetros del query string para Informes Varios.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        dict: Diccionario con los parámetros parseados:
            Parámetros requeridos:
            - reporte: Tipo de reporte (1=totalizado, 2=detallado)
            - fecha_desde: Fecha inicial (YYYY-MM-DD)
            - fecha_hasta: Fecha final (YYYY-MM-DD)

            Filtros de cabecera documento:
            - numero_desde: Número de documento inicial
            - numero_hasta: Número de documento final
            - prefijo: Prefijo del documento
            - tipos_documento_ids: Lista de IDs de tipos de documento
            - tercero_id: ID del tercero
            - vendedores_ids: Lista de IDs de vendedores
            - formas_pago_ids: Lista de IDs de formas de pago

            Filtros de items documento:
            - bodegas_ids: Lista de IDs de bodegas
            - bodegas_destino_ids: Lista de IDs de bodegas destino

            Filtros de producto:
            - producto_id: ID del producto
            - grupos_ids: Lista de IDs de grupos
            - subgrupos_ids: Lista de IDs de subgrupos
            - tipos_inventarios_ids: Lista de IDs de tipos de inventario
            - unidades_medida_ids: Lista de IDs de unidades de medida
            - referencia: Texto de referencia
    """
    q = request.query_params

    return {
        # Parámetros requeridos
        "reporte": parse_int_param(q, "reporte"),
        "fecha_desde": parse_str_param(q, "fecha_desde"),
        "fecha_hasta": parse_str_param(q, "fecha_hasta"),
        "option_key": parse_str_param(q, "option-key"),
        # Filtros de cabecera documento
        "numero_desde": parse_int_param(q, "numero_desde"),
        "numero_hasta": parse_int_param(q, "numero_hasta"),
        "prefijo": parse_str_param(q, "prefijo"),
        "prefijos": parse_str_list_param(q, "prefijos"),
        "tipos_documento_ids": parse_int_list_param(q, "tipos_documento"),
        "tercero_id": parse_int_param(q, "tercero"),
        "vendedores_ids": parse_int_list_param(q, "vendedores"),
        "formas_pago_ids": parse_int_list_param(q, "formas_pago"),
        # Filtros de items documento
        "bodegas_ids": parse_int_list_param(q, "bodegas"),
        "bodegas_destino_ids": parse_int_list_param(q, "bodegas_destino"),
        # Filtros de producto
        "producto_id": parse_int_param(q, "producto"),
        "grupos_ids": parse_int_list_param(q, "grupos"),
        "subgrupos_ids": parse_int_list_param(q, "subgrupos"),
        "tipos_inventarios_ids": parse_int_list_param(q, "tipos_inventarios"),
        "unidades_medida_ids": parse_int_list_param(q, "unidades_medida"),
        "referencia": parse_str_param(q, "referencia"),
    }


# =============================================================================
# VIEWSET
# =============================================================================


class InformesVariosViewSet(viewsets.GenericViewSet):
    """
    ViewSet para generar Informes de Inventario.

    Endpoints disponibles:
    - GET /api/inventario/informe/informes-varios/ - Informes Varios

    Permisos:
        Requiere el permiso 'inventory.view_documento'.

    Query Parameters:
        Requeridos:
            reporte (int): Tipo de reporte (1=totalizado, 2=detallado). **Requerido**.
            fecha_desde (str): Fecha inicial en formato YYYY-MM-DD. **Requerido**.
            fecha_hasta (str): Fecha final en formato YYYY-MM-DD. **Requerido**.

        Filtros de cabecera:
            option-key (str): Identificador de la opción del front (para estadísticas).
            numero_desde (int): Número de documento inicial.
            numero_hasta (int): Número de documento final.
            prefijo (str): Prefijo del documento.
            tipos_documento (str): IDs de tipos de documento separados por coma.
            tercero (int): ID del tercero.
            vendedores (str): IDs de vendedores separados por coma.
            formas_pago (str): IDs de formas de pago separados por coma.

        Filtros de items:
            bodegas (str): IDs de bodegas separados por coma.
            bodegas_destino (str): IDs de bodegas destino separados por coma.

        Filtros de producto:
            producto (int): ID del producto.
            grupos (str): IDs de grupos separados por coma.
            subgrupos (str): IDs de subgrupos separados por coma.
            tipos_inventarios (str): IDs de tipos de inventario separados por coma.
            unidades_medida (str): IDs de unidades de medida separados por coma.
            referencia (str): Texto de referencia para filtrar productos.

    Responses:
        200: PDF generado exitosamente (application/pdf).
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
        return Documento.objects.none()

    @action(
        detail=False,
        methods=["get"],
        url_path="informes-varios",
        url_name="informes-varios",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def informes_varios(self, request):
        """
        Genera y retorna el PDF de Informes Varios.

        El tipo de informe generado depende del parámetro 'reporte':
        - 1: Totalizado por documento (resumen de documentos)
        - 2: Detallado por documento (detalle de items)

        Returns:
            FileResponse: Archivo PDF con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_informes_varios_params(request)

            # Validar parámetros requeridos
            if params["reporte"] is None:
                return _error_parametro_requerido("reporte")

            if params["reporte"] not in [1, 2]:
                return _error_parametro_invalido(
                    "reporte",
                    "El parámetro 'reporte' debe ser 1 (totalizado) o 2 (detallado)",
                )

            if not params["fecha_desde"]:
                return _error_parametro_requerido("fecha_desde")

            if not params["fecha_hasta"]:
                return _error_parametro_requerido("fecha_hasta")

            # Validar rango de fechas
            try:
                validar_rango_fechas(params["fecha_desde"], params["fecha_hasta"])
            except ValueError as e:
                return _error_rango_fechas(str(e))

            # Validar rango de números si ambos están presentes
            if (
                params["numero_desde"] is not None
                and params["numero_hasta"] is not None
            ):
                if params["numero_hasta"] < params["numero_desde"]:
                    return _error_rango_numeros()

            # Crear DTO con parámetros de entrada
            params_dto = InformesVariosParamsDTO(
                reporte=params["reporte"],
                fecha_desde=params["fecha_desde"],
                fecha_hasta=params["fecha_hasta"],
                numero_desde=params["numero_desde"],
                numero_hasta=params["numero_hasta"],
                prefijo=params["prefijo"],
                prefijos=params["prefijos"],
                tipos_documento_ids=params["tipos_documento_ids"],
                tercero_id=params["tercero_id"],
                vendedores_ids=params["vendedores_ids"],
                formas_pago_ids=params["formas_pago_ids"],
                bodegas_ids=params["bodegas_ids"],
                bodegas_destino_ids=params["bodegas_destino_ids"],
                producto_id=params["producto_id"],
                grupos_ids=params["grupos_ids"],
                subgrupos_ids=params["subgrupos_ids"],
                tipos_inventarios_ids=params["tipos_inventarios_ids"],
                unidades_medida_ids=params["unidades_medida_ids"],
                referencia=params["referencia"],
                option_key=params["option_key"] or "",
            )

            formato = (request.query_params.get("formato") or "").strip().lower()
            if formato == "json":
                payload = InformesVariosService.generar_informe_json(
                    params=params_dto,
                )
                return Response(payload, status=status.HTTP_200_OK)

            return InformesVariosService.generar_informe_pdf(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            error_msg = str(e)
            logger.warning("Error de validación en Informes Varios: %s", error_msg)

            return _build_error_response(
                code="INF_005",
                message=error_msg,
                field="general",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Informes Varios PDF: %s", e)
            return _error_interno()

    @action(
        detail=False,
        methods=["get"],
        url_path="informes-varios/excel",
        url_name="informes-varios-excel",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def excel(self, request):
        """
        Genera y retorna el archivo Excel de Informes Varios.

        El tipo de informe generado depende del parámetro 'reporte':
        - 1: Totalizado por documento (resumen de documentos)
        - 2: Detallado por documento (detalle de items)

        Returns:
            HttpResponse: Archivo Excel con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_informes_varios_params(request)

            # Validar parámetros requeridos
            if params["reporte"] is None:
                return _error_parametro_requerido("reporte")

            if params["reporte"] not in [1, 2]:
                return _error_parametro_invalido(
                    "reporte",
                    "El parámetro 'reporte' debe ser 1 (totalizado) o 2 (detallado)",
                )

            if not params["fecha_desde"]:
                return _error_parametro_requerido("fecha_desde")

            if not params["fecha_hasta"]:
                return _error_parametro_requerido("fecha_hasta")

            # Validar rango de fechas
            try:
                validar_rango_fechas(params["fecha_desde"], params["fecha_hasta"])
            except ValueError as e:
                return _error_rango_fechas(str(e))

            # Validar rango de números si ambos están presentes
            if (
                params["numero_desde"] is not None
                and params["numero_hasta"] is not None
            ):
                if params["numero_hasta"] < params["numero_desde"]:
                    return _error_rango_numeros()

            # Crear DTO con parámetros de entrada
            params_dto = InformesVariosParamsDTO(
                reporte=params["reporte"],
                fecha_desde=params["fecha_desde"],
                fecha_hasta=params["fecha_hasta"],
                numero_desde=params["numero_desde"],
                numero_hasta=params["numero_hasta"],
                prefijo=params["prefijo"],
                prefijos=params["prefijos"],
                tipos_documento_ids=params["tipos_documento_ids"],
                tercero_id=params["tercero_id"],
                vendedores_ids=params["vendedores_ids"],
                formas_pago_ids=params["formas_pago_ids"],
                bodegas_ids=params["bodegas_ids"],
                bodegas_destino_ids=params["bodegas_destino_ids"],
                producto_id=params["producto_id"],
                grupos_ids=params["grupos_ids"],
                subgrupos_ids=params["subgrupos_ids"],
                tipos_inventarios_ids=params["tipos_inventarios_ids"],
                unidades_medida_ids=params["unidades_medida_ids"],
                referencia=params["referencia"],
                option_key=params["option_key"] or "",
            )

            # Delegar generación del Excel al servicio
            return InformesVariosExcelService.generar_informe_excel(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            error_msg = str(e)
            logger.warning(
                "Error de validación en Informes Varios Excel: %s", error_msg
            )

            return _build_error_response(
                code="INF_005",
                message=error_msg,
                field="general",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Informes Varios Excel: %s", e)
            return _error_interno()
