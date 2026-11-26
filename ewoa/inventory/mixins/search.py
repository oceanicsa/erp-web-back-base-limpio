"""
Mixins para funcionalidades de búsqueda
"""

from rest_framework import status
from rest_framework.response import Response


class SearchMixin:
    """
    Mixin para funcionalidades de búsqueda reutilizables
    """

    def perform_search(self, request, search_field="search", queryset=None):
        """
        Realizar búsqueda genérica

        Args:
            request: Request object
            search_field: Nombre del parámetro de búsqueda
            queryset: QuerySet base para la búsqueda

        Returns:
            Response con los resultados de la búsqueda
        """
        search_query = request.query_params.get(search_field, "")

        if not queryset:
            queryset = self.get_queryset()

        if search_query:
            # Buscar en el campo etiqueta usando icontains
            queryset = queryset.filter(etiqueta__icontains=search_query)

        # Ordenar por etiqueta
        queryset = queryset.order_by("etiqueta")

        # Serializar los resultados
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def perform_search_optimized(self, request, search_field="search"):
        """
        Realizar búsqueda optimizada usando selectors

        Args:
            request: Request object
            search_field: Nombre del parámetro de búsqueda

        Returns:
            Response con los resultados de la búsqueda
        """
        search_query = request.query_params.get(search_field, "")

        # Usar selector optimizado si está disponible
        if hasattr(self, "selector_class"):
            results = self.selector_class.get_etiquetas_for_display(search_query)
            return Response(results, status=status.HTTP_200_OK)

        # Fallback al método estándar
        return self.perform_search(request, search_field)
