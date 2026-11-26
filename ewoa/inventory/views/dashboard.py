"""
Vista para las métricas y estadísticas del Dashboard.

Este módulo expone endpoints para obtener datos del dashboard financiero.

Endpoints:
    GET /api/inventario/dashboard/ventas-kpi/ - Obtiene KPIs de ventas
    GET /api/inventario/dashboard/ventas-semana/ - Obtiene ventas de los últimos 7 días
    GET /api/inventario/dashboard/inventario-kpi/ - Obtiene KPIs de inventario
    GET /api/inventario/dashboard/ventas-mensuales/ - Obtiene ventas por mes
    GET /api/inventario/dashboard/productos-top/ - Obtiene productos más vendidos
    GET /api/inventario/dashboard/categorias-inventario/ - Obtiene categorías por valor
    GET /api/inventario/dashboard/bodegas-top-ventas/ - Obtiene bodegas con más ventas
    GET /api/inventario/dashboard/balance-facturacion/ - Balance operativo facturación
"""

import logging

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ewoa.inventory.services.alerta_inventario_service import AlertaInventarioService
from ewoa.inventory.services.dashboard_balance_negocio_access import (
    user_puede_ver_dashboard_balance_negocio,
)
from ewoa.inventory.services.dashboard_service import DashboardService
from ewoa.utils.request_parsers import parse_int_param

logger = logging.getLogger(__name__)


def _bodega_id_desde_query(request) -> int | None:
    bodega_id = parse_int_param(request.query_params, "bodega_id", default=None)
    if bodega_id is not None and bodega_id <= 0:
        return None
    return bodega_id


class DashboardViewSet(viewsets.ViewSet):
    """
    ViewSet para obtener métricas y estadísticas del dashboard.
    """

    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["get"], url_path="ventas-kpi")
    def ventas_kpi(self, request):
        """
        Obtiene los KPIs de ventas pagadas (hoy, mes, año).

        Returns:
            {'hoy': float, 'mes': float, 'anio': float}
        """
        try:
            data = DashboardService.obtener_ventas_kpi(
                bodega_id=_bodega_id_desde_query(request)
            )
            return Response(data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error al obtener KPIs de ventas: {str(e)}", exc_info=True)
            return Response(
                {"error": "Error al obtener KPIs de ventas"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="ventas-semana")
    def ventas_semana(self, request):
        """
        Obtiene las ventas diarias de los últimos 7 días.

        Returns:
            List de Dict con fecha, dia, total
        """
        try:
            data = DashboardService.obtener_ventas_semana(
                bodega_id=_bodega_id_desde_query(request)
            )
            return Response(data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error al obtener ventas semanales: {str(e)}", exc_info=True)
            return Response(
                {"error": "Error al obtener ventas semanales"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="inventario-kpi")
    def inventario_kpi(self, request):
        """
        Obtiene los KPIs de inventario.

        Returns:
            {'valor_total': float, 'stock_total': float, 'productos_activos': int}
        """
        try:
            data = DashboardService.obtener_inventario_kpi(
                bodega_id=_bodega_id_desde_query(request)
            )
            data["alerta_inventario"] = AlertaInventarioService.evaluar_dashboard(
                request.user
            )
            return Response(data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(
                f"Error al obtener KPIs de inventario: {str(e)}", exc_info=True
            )
            return Response(
                {"error": "Error al obtener KPIs de inventario"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="ventas-mensuales")
    def ventas_mensuales(self, request):
        """
        Obtiene las ventas mensuales.

        Query params:
            - meses (int): Número de meses a consultar (3, 6, 12 o 24, default: 12)

        Returns:
            List de Dict con mes, mes_numero, anio, total, fecha
        """
        try:
            meses = parse_int_param(request.query_params, "meses", default=12)
            if meses not in [3, 6, 12, 24]:
                meses = 12

            data = DashboardService.obtener_ventas_mensuales(
                meses=meses,
                bodega_id=_bodega_id_desde_query(request),
            )
            return Response(data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(f"Error al obtener ventas mensuales: {str(e)}", exc_info=True)
            return Response(
                {"error": "Error al obtener ventas mensuales"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="productos-top")
    def productos_top(self, request):
        """
        Obtiene los productos más vendidos de un período específico.

        Query params:
            - limite (int): Número de productos a retornar (5, 10 o 20, default: 10)
            - mes (int): Mes a consultar (1-12, default: mes actual)
            - anio (int): Año a consultar (default: año actual)

        Returns:
            Dict con:
            - productos: List de Dict con producto_id, producto_nombre, categoria,
              cantidad_vendida, cantidad_vendida_anterior, variacion_porcentual, valor_total
            - tendencia_general: Dict con total_actual, total_anterior, variacion_porcentual
            - periodo: Dict con mes y anio del período consultado
        """
        try:
            limite = parse_int_param(request.query_params, "limite", default=10)
            if limite not in [5, 10, 20]:
                limite = 10

            # Obtener mes y año del query params (default: mes actual)
            from django.utils import timezone

            ahora = timezone.now()
            mes = parse_int_param(request.query_params, "mes", default=ahora.month)
            anio = parse_int_param(request.query_params, "anio", default=ahora.year)

            # Validar mes
            if mes < 1 or mes > 12:
                mes = ahora.month

            bodega_id = _bodega_id_desde_query(request)
            productos = DashboardService.obtener_productos_mas_vendidos(
                limite=limite, mes=mes, anio=anio, bodega_id=bodega_id
            )
            tendencia = DashboardService.obtener_tendencia_ventas_general(
                mes=mes, anio=anio, bodega_id=bodega_id
            )

            # Verificar si es el primer mes disponible (enero 2024)
            es_primer_mes = anio == 2024 and mes == 1

            return Response(
                {
                    "productos": productos,
                    "tendencia_general": tendencia,
                    "periodo": {"mes": mes, "anio": anio},
                    "es_primer_mes": es_primer_mes,
                },
                status=status.HTTP_200_OK,
            )
        except Exception as e:
            logger.error(f"Error al obtener productos top: {str(e)}", exc_info=True)
            return Response(
                {"error": "Error al obtener productos más vendidos"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="categorias-inventario")
    def categorias_inventario(self, request):
        """
        Obtiene las categorías (grupos) de inventario ordenadas por valor en stock.

        Query params:
            - limite (int, optional): Número máximo de categorías. Si no se especifica, retorna todas.

        Returns:
            List de Dict con nombre, valor, stock, productos_count
        """
        try:
            # Si no se especifica límite, devolver todas (None)
            limite_str = request.query_params.get("limite", None)
            limite = int(limite_str) if limite_str else None

            # Si se especifica límite, validar que sea positivo
            if limite is not None and limite < 1:
                limite = 5

            data = DashboardService.obtener_categorias_inventario(
                limite=limite,
                bodega_id=_bodega_id_desde_query(request),
            )
            return Response(data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(
                f"Error al obtener categorías de inventario: {str(e)}", exc_info=True
            )
            return Response(
                {"error": "Error al obtener categorías de inventario"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="bodegas-top-ventas")
    def bodegas_top_ventas(self, request):
        """
        Obtiene las bodegas con más ventas en el mes actual.

        Query params:
            - limite (int): Número máximo de bodegas (3, 5 o 10, default: 5)

        Returns:
            Dict con:
            - bodegas: List de Dict con id, nombre, prefijo, valor_ventas
            - total_bodegas: int (cantidad total de bodegas activas)
        """
        try:
            limite = parse_int_param(request.query_params, "limite", default=5)
            if limite not in [3, 5, 10]:
                limite = 5

            data = DashboardService.obtener_bodegas_top_ventas(
                limite=limite,
                bodega_id=_bodega_id_desde_query(request),
            )
            return Response(data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.error(
                f"Error al obtener bodegas top ventas: {str(e)}", exc_info=True
            )
            return Response(
                {"error": "Error al obtener bodegas con más ventas"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="balance-facturacion")
    def balance_facturacion(self, request):
        """
        Balance operativo de facturación (ventas, devoluciones, compras, gastos).

        Query params:
            - periodicidad (str): mes | anio (default: mes)
            - bodega_id (int, opcional): filtra por bodega
        """
        if not user_puede_ver_dashboard_balance_negocio(request.user):
            raise PermissionDenied()

        periodicidad = request.query_params.get("periodicidad", "mes")
        try:
            data = DashboardService.obtener_balance_facturacion(
                periodicidad=periodicidad,
                bodega_id=_bodega_id_desde_query(request),
            )
            return Response(data, status=status.HTTP_200_OK)
        except ValueError:
            return Response(
                {"error": "periodicidad inválida"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.error(
                f"Error al obtener balance facturación: {str(e)}", exc_info=True
            )
            return Response(
                {"error": "Error al obtener balance de facturación"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
