"""
Vista para el informe de Productos Más Vendidos.

Este módulo expone los endpoints para exportar el informe de productos más vendidos
a PDF y Excel.

Endpoints:
    GET /api/inventario/productos-mas-vendidos/datos
    GET /api/inventario/productos-mas-vendidos/pdf
    GET /api/inventario/productos-mas-vendidos/excel

Especificaciones:
    - Los productos se ordenan de mayor a menor cantidad de ventas.
    - Muestra: orden, código, descripción, referencia, cantidad vendida,
      valor venta, valor costo, utilidad, %rentabilidad.
"""

import logging

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_int_list_param,
    parse_int_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================


def _parse_productos_mas_vendidos_params(request) -> dict:
    """
    Extrae y parsea los parámetros del query string para Productos Más Vendidos.

    Args:
        request: Request HTTP de Django REST Framework.

    Returns:
        dict: Diccionario con los parámetros parseados:
            Parámetros requeridos:
            - fecha_desde: Fecha inicial (YYYY-MM-DD)
            - fecha_hasta: Fecha final (YYYY-MM-DD)

            Parámetros opcionales:
            - referencia: Texto de referencia para filtrar productos
            - grupos: Lista de IDs de grupos de productos
            - producto_id: ID del producto específico a filtrar
            - bodegas: Lista de IDs de bodegas a filtrar
            - limite: Límite de resultados a retornar
            - ordenar_por: Campo por el cual ordenar ('cantidad', 'valor', 'rentabilidad')
            - option_key: Identificador de la opción del front (para estadísticas)
    """
    q = request.query_params

    # Parsear límite
    limite_str = parse_str_param(q, "limite")
    limite = None
    if limite_str:
        try:
            limite = int(limite_str)
        except (ValueError, TypeError):
            limite = None

    # Parsear ordenar_por (default: cantidad)
    ordenar_por = parse_str_param(q, "ordenar_por") or "cantidad"
    # Validar que sea un valor permitido
    if ordenar_por not in ["cantidad", "valor", "rentabilidad"]:
        ordenar_por = "cantidad"

    return {
        # Parámetros requeridos
        "fecha_desde": parse_str_param(q, "fecha_desde"),
        "fecha_hasta": parse_str_param(q, "fecha_hasta"),
        # Parámetros opcionales
        "referencia": parse_str_param(q, "referencia"),
        "grupos_ids": parse_int_list_param(q, "grupos"),
        "producto_id": parse_int_param(q, "producto_id")
        or parse_int_param(q, "productos"),
        "bodegas_ids": parse_int_list_param(q, "bodegas"),
        "limite": limite,
        "ordenar_por": ordenar_por,
        "option_key": parse_str_param(q, "option-key"),
    }


def _params_dto_o_error(request):
    """
    Valida query params y devuelve DTO o Response de error HTTP.
    """
    from ewoa.inventory.services.productos_mas_vendidos_service import (
        ProductosMasVendidosParamsDTO,
    )

    params = _parse_productos_mas_vendidos_params(request)

    if not params["fecha_desde"]:
        return None, Response(
            {
                "error": "El parámetro 'fecha_desde' es requerido",
                "code": "PMASV_006",
                "message": "Debe seleccionar la fecha desde.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not params["fecha_hasta"]:
        return None, Response(
            {
                "error": "El parámetro 'fecha_hasta' es requerido",
                "code": "PMASV_006",
                "message": "Debe seleccionar la fecha hasta.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        validar_rango_fechas(params["fecha_desde"], params["fecha_hasta"])
    except ValueError as exc:
        return None, Response(
            {
                "error": str(exc),
                "code": "PMASV_006",
                "message": str(exc),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    params_dto = ProductosMasVendidosParamsDTO(
        fecha_desde=params["fecha_desde"],
        fecha_hasta=params["fecha_hasta"],
        referencia=params["referencia"],
        grupos_ids=params["grupos_ids"],
        producto_id=params.get("producto_id"),
        bodegas_ids=params.get("bodegas_ids") or None,
        limite=params.get("limite"),
        ordenar_por=params.get("ordenar_por", "cantidad"),
        option_key=params["option_key"] or "",
    )
    return params_dto, None


# =============================================================================
# VIEWSET
# =============================================================================


class ProductosMasVendidosExportView(viewsets.GenericViewSet):
    """
    ViewSet para exportar el informe de Productos Más Vendidos a PDF y Excel.

    Este endpoint genera un informe PDF que muestra los productos ordenados
    de mayor a menor según su cantidad de ventas, incluyendo métricas de
    valor, costo, utilidad y rentabilidad.

    Endpoint:
        GET /api/inventario/productos-mas-vendidos/pdf

    Permisos:
        Requiere el permiso 'inventory.view_producto'.

    Query Parameters:
        Requeridos:
            fecha_desde (str): Fecha inicial en formato YYYY-MM-DD. **Requerido**.
            fecha_hasta (str): Fecha final en formato YYYY-MM-DD. **Requerido**.

        Opcionales:
            option-key (str): Identificador de la opción del front (para estadísticas).
            referencia (str): Texto de referencia para filtrar productos.
            grupos (str): IDs de grupos de productos separados por coma.
            producto_id (int): ID del producto específico a filtrar.
            bodegas (str): IDs de bodegas separados por coma.
            limite (int): Límite de resultados a retornar (ej: 10, 20, 50, 100).
            ordenar_por (str): Campo por el cual ordenar: 'cantidad', 'valor', 'rentabilidad' (default: 'cantidad').

    Responses:
        200 OK: PDF generado exitosamente (application/pdf).
            El PDF contiene:
            - Encabezado con logo, nombre empresa y NIT
            - Título del informe
            - Filtros aplicados
            - Tabla de productos con columnas:
                - Orden (consecutivo 1..n)
                - Código del producto
                - Descripción
                - Referencia
                - Cantidad vendida
                - Valor venta
                - Valor costo
                - Utilidad
                - % Rentabilidad
            - Totales generales
            - Paginación en pie de página
            - Fecha y hora de generación

        400 Bad Request: Error de validación.
            Códigos de error:
            - PMASV_006: Parámetros no válidos
            Causas:
            - Falta fecha_desde o fecha_hasta
            - fecha_desde > fecha_hasta
            - Formato de fecha inválido

        403 Forbidden: Usuario sin permiso.
            Utiliza DjangoModelPermissions con el modelo Producto.
            El usuario requiere el permiso 'inventory.view_producto'.

        500 Internal Server Error: Error interno del servidor.

    Reglas de Negocio:
        - La fecha desde no puede ser mayor a la fecha hasta.
        - Los productos se ordenan de mayor a menor cantidad de ventas.
        - Solo se incluyen documentos confirmados y no anulados.
        - Solo se incluyen documentos de tipo venta (naturaleza 'S').

    Ejemplos:
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31&grupos=1,2,3
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31&referencia=ABC
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31&producto_id=42
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31&bodegas=1,2
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31&limite=10&ordenar_por=cantidad
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31&limite=20&ordenar_por=valor
        GET /api/inventario/productos-mas-vendidos/pdf/?fecha_desde=2024-01-01&fecha_hasta=2024-12-31&limite=50&ordenar_por=rentabilidad
    """

    permission_classes = [DjangoModelPermissions]

    def get_queryset(self):
        """
        Retorna un queryset vacío para satisfacer DjangoModelPermissions.

        Este ViewSet no opera directamente sobre un modelo, pero necesita
        un queryset para que DjangoModelPermissions funcione correctamente.
        """
        from ewoa.inventory.models import Producto

        return Producto.objects.none()

    @action(
        detail=False,
        methods=["get"],
        url_path="datos",
        url_name="datos",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def datos(self, request):
        """JSON del informe (análisis IA y consultas en pantalla)."""
        try:
            params_dto, error_response = _params_dto_o_error(request)
            if error_response is not None:
                return error_response

            from ewoa.inventory.services.productos_mas_vendidos_service import (
                ProductosMasVendidosService,
            )

            payload = ProductosMasVendidosService.respuesta_json_datos(params_dto)
            return Response(payload, status=status.HTTP_200_OK)
        except ValueError as exc:
            logger.warning(
                "Error de validación en Productos Más Vendidos datos: %s",
                exc,
            )
            return Response(
                {
                    "error": str(exc),
                    "code": "PMASV_006",
                    "message": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as exc:
            logger.exception(
                "Error generando Productos Más Vendidos datos: %s",
                exc,
            )
            return Response(
                {"error": "Error interno al generar el reporte"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        url_path="pdf",
        url_name="pdf",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def pdf(self, request):
        """
        Genera y retorna el PDF de Productos Más Vendidos.

        El informe muestra los productos ordenados de mayor a menor según
        su cantidad de ventas, con métricas de valor, costo, utilidad y rentabilidad.

        Returns:
            FileResponse: Archivo PDF con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_productos_mas_vendidos_params(request)

            # Validar parámetros requeridos
            if not params["fecha_desde"]:
                return Response(
                    {
                        "error": "El parámetro 'fecha_desde' es requerido",
                        "code": "PMASV_006",
                        "message": "Debe seleccionar la fecha desde.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not params["fecha_hasta"]:
                return Response(
                    {
                        "error": "El parámetro 'fecha_hasta' es requerido",
                        "code": "PMASV_006",
                        "message": "Debe seleccionar la fecha hasta.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Validar rango de fechas
            try:
                validar_rango_fechas(params["fecha_desde"], params["fecha_hasta"])
            except ValueError as e:
                return Response(
                    {
                        "error": str(e),
                        "code": "PMASV_006",
                        "message": str(e),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Generar informe usando el servicio
            from ewoa.inventory.services.productos_mas_vendidos_service import (
                ProductosMasVendidosParamsDTO,
                ProductosMasVendidosService,
            )

            # Crear DTO con parámetros de entrada
            params_dto = ProductosMasVendidosParamsDTO(
                fecha_desde=params["fecha_desde"],
                fecha_hasta=params["fecha_hasta"],
                referencia=params["referencia"],
                grupos_ids=params["grupos_ids"],
                producto_id=params.get("producto_id"),
                bodegas_ids=params.get("bodegas_ids") or None,
                limite=params.get("limite"),
                ordenar_por=params.get("ordenar_por", "cantidad"),
                option_key=params["option_key"] or "",
            )

            # Delegar generación del PDF al servicio
            return ProductosMasVendidosService.export_productos_mas_vendidos_pdf(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Productos Más Vendidos: %s", e)
            return Response(
                {
                    "error": str(e),
                    "code": "PMASV_006",
                    "message": str(e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Productos Más Vendidos PDF: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        url_path="excel",
        url_name="excel",
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def excel(self, request):
        """
        Genera y retorna el Excel de Productos Más Vendidos.

        Returns:
            HttpResponse: Archivo Excel con el informe.
            Response: Error en caso de validación fallida o excepción.
        """
        try:
            params = _parse_productos_mas_vendidos_params(request)

            # Validar parámetros requeridos
            if not params["fecha_desde"]:
                return Response(
                    {
                        "error": "El parámetro 'fecha_desde' es requerido",
                        "code": "PMASV_006",
                        "message": "Debe seleccionar la fecha desde.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not params["fecha_hasta"]:
                return Response(
                    {
                        "error": "El parámetro 'fecha_hasta' es requerido",
                        "code": "PMASV_006",
                        "message": "Debe seleccionar la fecha hasta.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Validar rango de fechas
            try:
                validar_rango_fechas(params["fecha_desde"], params["fecha_hasta"])
            except ValueError as e:
                return Response(
                    {
                        "error": str(e),
                        "code": "PMASV_006",
                        "message": str(e),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            from ewoa.inventory.services.productos_mas_vendidos_excel_service import (
                ProductosMasVendidosExcelService,
            )
            from ewoa.inventory.services.productos_mas_vendidos_service import (
                ProductosMasVendidosParamsDTO,
            )

            params_dto = ProductosMasVendidosParamsDTO(
                fecha_desde=params["fecha_desde"],
                fecha_hasta=params["fecha_hasta"],
                referencia=params["referencia"],
                grupos_ids=params["grupos_ids"],
                producto_id=params.get("producto_id"),
                bodegas_ids=params.get("bodegas_ids") or None,
                limite=params.get("limite"),
                ordenar_por=params.get("ordenar_por", "cantidad"),
                option_key=params["option_key"] or "",
            )

            return ProductosMasVendidosExcelService.generar_excel(
                request=request,
                params=params_dto,
            )

        except ValueError as e:
            logger.warning("Error de validación en Productos Más Vendidos Excel: %s", e)
            return Response(
                {
                    "error": str(e),
                    "code": "PMASV_006",
                    "message": str(e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception("Error generando Productos Más Vendidos Excel: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
