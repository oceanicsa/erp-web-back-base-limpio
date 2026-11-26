"""
Vista para el informe de Gráfico de Ventas.

Este módulo expone los endpoints para generar el informe de Gráfico de Ventas.

Endpoints:
    GET /api/inventario/informe/grafico-ventas - Generar reporte (datos JSON)
    GET /api/inventario/informe/grafico-ventas/export/pdf - Exportar a PDF
    GET /api/inventario/informe/grafico-ventas/export/excel - Exportar a Excel

Especificaciones:
    - Permite visualizar ventas agrupadas por diferentes criterios.
    - Soporta gráficos de barras y líneas.
    - Exportación a PDF y Excel.
"""

import logging
from typing import Tuple

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_bool_param,
    parse_int_list_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)


# =============================================================================
# CONSTANTES
# =============================================================================

ERROR_CODE = "GFACVE_006"
PERMISSION_CODE = "GFACVE_001"


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================


def _parse_grafico_ventas_params(request) -> dict:
    """
    Extrae y parsea los parámetros del query string para Gráfico de Ventas.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        dict: Diccionario con los parámetros parseados:
            Parámetros requeridos:
            - fecha_desde: Fecha inicial (YYYY-MM-DD)
            - fecha_hasta: Fecha final (YYYY-MM-DD)
            - dato_graficar: 'valor' o 'cantidad'
            - incluir_impuestos: boolean
            - agrupacion: Tipo de agrupación
            - tipo_grafico: 'lineal' o 'barras'
            - serie: 'total', 'mes' o 'año'

            Parámetros opcionales:
            - documentos: Lista de IDs de documentos
            - option_key: Identificador de la opción del front
    """
    q = request.query_params

    return {
        # Parámetros requeridos
        "fecha_desde": parse_str_param(q, "fecha_desde"),
        "fecha_hasta": parse_str_param(q, "fecha_hasta"),
        "dato_graficar": parse_str_param(q, "dato_graficar"),
        "incluir_impuestos": parse_bool_param(q, "incluir_impuestos", default=True),
        "agrupacion": parse_str_param(q, "agrupacion"),
        "tipo_grafico": parse_str_param(q, "tipo_grafico"),
        "serie": parse_str_param(q, "serie"),
        # Parámetros opcionales
        "documentos_ids": parse_int_list_param(q, "documentos"),
        "option_key": parse_str_param(q, "option-key"),
    }


def _validar_parametros_requeridos(params: dict) -> Tuple[bool, dict]:
    """
    Valida que todos los parámetros requeridos estén presentes.

    Args:
        params: Diccionario con los parámetros parseados.

    Returns:
        Tupla (es_valido, error_response).
    """
    # Fecha desde
    if not params["fecha_desde"]:
        return False, {
            "error": "El parámetro 'fecha_desde' es requerido",
            "code": ERROR_CODE,
            "message": "Debe seleccionar la fecha desde.",
        }

    # Fecha hasta
    if not params["fecha_hasta"]:
        return False, {
            "error": "El parámetro 'fecha_hasta' es requerido",
            "code": ERROR_CODE,
            "message": "Debe seleccionar la fecha hasta.",
        }

    # Dato a graficar
    if not params["dato_graficar"]:
        return False, {
            "error": "El parámetro 'dato_graficar' es requerido",
            "code": ERROR_CODE,
            "message": "Debe seleccionar qué dato graficar.",
        }

    if params["dato_graficar"] not in ["valor", "cantidad"]:
        return False, {
            "error": "El parámetro 'dato_graficar' debe ser 'valor' o 'cantidad'",
            "code": ERROR_CODE,
            "message": "El dato a graficar debe ser 'valor' o 'cantidad'.",
        }

    # Agrupación
    if not params["agrupacion"]:
        return False, {
            "error": "El parámetro 'agrupacion' es requerido",
            "code": ERROR_CODE,
            "message": "Debe seleccionar un tipo de agrupación.",
        }

    agrupaciones_validas = [
        "dia",
        "mes",
        "tercero",
        "grupo_producto",
        "vendedor",
        "bodega",
        "dia_semana",
        "ciudad_tercero",
        "tipo_tercero",
    ]
    if params["agrupacion"] not in agrupaciones_validas:
        return False, {
            "error": f"El parámetro 'agrupacion' debe ser uno de: {', '.join(agrupaciones_validas)}",
            "code": ERROR_CODE,
            "message": "El tipo de agrupación seleccionado no es válido.",
        }

    # Tipo de gráfico
    if not params["tipo_grafico"]:
        return False, {
            "error": "El parámetro 'tipo_grafico' es requerido",
            "code": ERROR_CODE,
            "message": "Debe seleccionar un tipo de gráfico.",
        }

    if params["tipo_grafico"] not in ["lineal", "barras"]:
        return False, {
            "error": "El parámetro 'tipo_grafico' debe ser 'lineal' o 'barras'",
            "code": ERROR_CODE,
            "message": "El tipo de gráfico debe ser 'lineal' o 'barras'.",
        }

    # Serie
    if not params["serie"]:
        return False, {
            "error": "El parámetro 'serie' es requerido",
            "code": ERROR_CODE,
            "message": "Debe seleccionar un tipo de serie.",
        }

    if params["serie"] not in ["total", "mes", "año"]:
        return False, {
            "error": "El parámetro 'serie' debe ser 'total', 'mes' o 'año'",
            "code": ERROR_CODE,
            "message": "El tipo de serie debe ser 'total', 'mes' o 'año'.",
        }

    return True, {}


def _validar_y_crear_dto(request) -> tuple:
    """
    Valida los parámetros de la request y crea el DTO.

    Esta función centraliza la lógica común de validación y creación de DTO
    que se repite en list, export_pdf y export_excel.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        Tupla (es_valido, resultado):
            - Si es_valido=True: resultado es el DTO GraficoVentasParamsDTO
            - Si es_valido=False: resultado es Response con el error
    """
    from ewoa.inventory.services.grafico_ventas_service import GraficoVentasParamsDTO

    params = _parse_grafico_ventas_params(request)

    # Validar parámetros requeridos
    es_valido, error = _validar_parametros_requeridos(params)
    if not es_valido:
        return False, Response(error, status=status.HTTP_400_BAD_REQUEST)

    # Validar rango de fechas
    try:
        validar_rango_fechas(params["fecha_desde"], params["fecha_hasta"])
    except ValueError as e:
        return False, Response(
            {
                "error": str(e),
                "code": ERROR_CODE,
                "message": str(e),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Crear DTO con parámetros de entrada
    params_dto = GraficoVentasParamsDTO(
        fecha_desde=params["fecha_desde"],
        fecha_hasta=params["fecha_hasta"],
        dato_graficar=params["dato_graficar"],
        incluir_impuestos=params["incluir_impuestos"],
        agrupacion=params["agrupacion"],
        tipo_grafico=params["tipo_grafico"],
        serie=params["serie"],
        documentos_ids=params["documentos_ids"],
        option_key=params["option_key"] or "",
    )

    return True, params_dto


# =============================================================================
# VIEWSET
# =============================================================================


class GraficoVentasViewSet(viewsets.GenericViewSet):
    """
    ViewSet para el informe de Gráfico de Ventas.

    Este endpoint genera un informe gráfico que muestra las ventas agrupadas
    por diferentes criterios, con soporte para gráficos de barras y líneas.

    Endpoints:
        GET /api/inventario/informe/grafico-ventas - Generar reporte
        GET /api/inventario/informe/grafico-ventas/export/pdf - Exportar a PDF
        GET /api/inventario/informe/grafico-ventas/export/excel - Exportar a Excel

    Permisos:
        Requiere el permiso 'inventory.view_documento'.

    Query Parameters:
        Requeridos:
            fecha_desde (str): Fecha inicial en formato YYYY-MM-DD.
            fecha_hasta (str): Fecha final en formato YYYY-MM-DD.
            dato_graficar (str): 'valor' o 'cantidad'.
            incluir_impuestos (bool): Si incluir impuestos en los valores.
            agrupacion (str): Tipo de agrupación (dia, mes, tercero, etc.).
            tipo_grafico (str): 'lineal' o 'barras'.
            serie (str): 'total', 'mes' o 'año'.

        Opcionales:
            documentos (str): IDs de documentos separados por coma.
            option-key (str): Identificador de la opción del front.

    Responses:
        200 OK: Reporte generado exitosamente.
            {
                "message": "Reporte generado exitosamente",
                "data": {
                    "grafica": {},
                    "resumen": {},
                    "parametros": {}
                }
            }

        400 Bad Request: Error de validación.
            Código: GFACVE_006
            Causas:
            - Falta algún parámetro requerido
            - fecha_desde > fecha_hasta
            - Valor inválido para agrupacion, tipo_grafico o serie

        403 Forbidden: Usuario sin permiso.
            Código: GFACVE_001
            Mensaje: No tiene permiso para generar informes de gráfico de ventas.

        500 Internal Server Error: Error interno del servidor.

    Reglas de Negocio:
        - Fecha desde no puede ser mayor a fecha hasta.
        - Agrupación debe ser una opción válida del diccionario de datos.
        - Tipo de gráfico debe ser lineal o barras.
        - Serie debe ser total, mes o año.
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

    def list(self, request):
        """
        Genera y retorna los datos del informe de Gráfico de Ventas.

        Returns:
            Response: JSON con los datos del gráfico, resumen y parámetros.
        """
        try:
            # Validar parámetros y crear DTO
            es_valido, resultado = _validar_y_crear_dto(request)
            if not es_valido:
                return resultado  # Es Response con error

            params_dto = resultado

            # Generar informe usando el servicio
            from ewoa.inventory.services.grafico_ventas_service import (
                GraficoVentasService,
            )

            # Obtener datos del informe
            datos = GraficoVentasService.obtener_datos_informe(
                request=request,
                params=params_dto,
            )

            return Response(
                {
                    "message": "Reporte generado exitosamente",
                    "data": datos,
                }
            )

        except ValueError as e:
            logger.warning("Error de validación en Gráfico de Ventas: %s", e)
            return Response(
                {
                    "error": str(e),
                    "code": ERROR_CODE,
                    "message": str(e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Gráfico de Ventas: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        url_path="export/pdf",
        url_name="export-pdf",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def export_pdf(self, request):
        """
        Genera y retorna el PDF del informe de Gráfico de Ventas.

        Returns:
            FileResponse: Archivo PDF con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            # Validar parámetros y crear DTO
            es_valido, resultado = _validar_y_crear_dto(request)
            if not es_valido:
                return resultado  # Es Response con error

            params_dto = resultado

            # Generar PDF usando el servicio
            from ewoa.inventory.services.grafico_ventas_service import (
                GraficoVentasService,
            )

            # Exportar a PDF
            return GraficoVentasService.exportar_pdf(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Gráfico de Ventas PDF: %s", e)
            return Response(
                {
                    "error": str(e),
                    "code": ERROR_CODE,
                    "message": str(e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Gráfico de Ventas PDF: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte PDF"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        url_path="export/excel",
        url_name="export-excel",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def export_excel(self, request):
        """
        Genera y retorna el Excel del informe de Gráfico de Ventas.

        Returns:
            HttpResponse: Archivo Excel con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            # Validar parámetros y crear DTO
            es_valido, resultado = _validar_y_crear_dto(request)
            if not es_valido:
                return resultado  # Es Response con error

            params_dto = resultado

            # Generar Excel usando el servicio
            from ewoa.inventory.services.grafico_ventas_service import (
                GraficoVentasService,
            )

            # Exportar a Excel
            return GraficoVentasService.exportar_excel(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Gráfico de Ventas Excel: %s", e)
            return Response(
                {
                    "error": str(e),
                    "code": ERROR_CODE,
                    "message": str(e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Gráfico de Ventas Excel: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte Excel"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
