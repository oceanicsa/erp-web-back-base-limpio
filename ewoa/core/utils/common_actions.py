"""
Mixin con acciones comunes para ViewSets.
"""

from django.core.exceptions import FieldDoesNotExist
from django.db.models import Q
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.core.utils.dynamic_serializers import create_display_serializer
from ewoa.utils.permissions import get_dynamic_permissions


class CommonActionsMixin:
    """
    Mixin que proporciona acciones comunes que se repiten en todos los ViewSets.
    """

    def get_permission_name(self):
        """Obtiene el nombre del permiso basado en el modelo.

        Ejemplo: 'core.view_regimen'
        """
        model_name = self.queryset.model._meta.model_name
        app_label = self.queryset.model._meta.app_label
        return f"{app_label}.view_{model_name}"

    def _search_display_name_queryset(self, base_queryset, search):
        """
        Filtra por descripcion o por search_fields del ViewSet.
        """
        model = base_queryset.model
        try:
            model._meta.get_field("descripcion")
            return base_queryset.filter(descripcion__unaccent=search)
        except FieldDoesNotExist:
            pass

        search_fields = getattr(self, "search_fields", None) or []
        if not search_fields:
            return base_queryset.none()

        query = Q()
        for field in search_fields:
            query |= Q(**{f"{field}__unaccent": search})
        return base_queryset.filter(query)

    def _search_display_serializer_class(self):
        """Serializer para autocomplete: solo value + display_name.

        display_serializer_class suele ser ReadSerializer (list/retrieve);
        no reutilizarlo si no expone el contrato del autocomplete.
        """
        search_cls = getattr(self, "search_display_serializer_class", None)
        if search_cls is not None:
            return search_cls

        display_cls = getattr(self, "display_serializer_class", None)
        if display_cls is not None:
            meta = getattr(display_cls, "Meta", None)
            fields = getattr(meta, "fields", None)
            if fields == ["value", "display_name"]:
                return display_cls

        return create_display_serializer(self.queryset.model)

    @action(detail=False, methods=["get"], permission_classes=[DjangoModelPermissions])
    def search_display_name(self, request):
        """Búsqueda autocomplete (descripcion o search_fields del ViewSet).

        Retorna {"value": id, "display_name": ...}.
        """
        # Obtener permiso dinámico
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        # Verificar permisos
        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        search = request.query_params.get("search", None)
        base_queryset = self.get_queryset()
        if search:
            queryset = self._search_display_name_queryset(base_queryset, search)
        else:
            queryset = base_queryset.all()

        SearchSerializer = self._search_display_serializer_class()
        serializer = SearchSerializer(queryset, many=True)

        return Response(serializer.data)

    @action(
        detail=False,
        methods=["get"],
        url_path="all-display-name",
        permission_classes=[DjangoModelPermissions],
    )
    def all_display_name(self, request):
        """Retorna todos los registros del modelo en formato display.

        No requiere parámetros y siempre retorna formato simplificado: {"value": id,
        "display_name": descripcion}

        Este método es genérico y puede ser usado en cualquier ViewSet que herede de
        CustomModelViewSet (que incluye CommonActionsMixin).
        """
        # Obtener permiso dinámico
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        # Verificar permisos
        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Obtener todos los registros usando get_queryset() para respetar filtros base
        queryset = self.get_queryset()

        # Usar el serializador de display dinámico (solo value y display_name)
        DisplaySerializer = create_display_serializer(self.queryset.model)
        serializer = DisplaySerializer(queryset, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["get"],
        url_path="display-name",
        permission_classes=[DjangoModelPermissions],
    )
    def display_name(self, request, pk=None):
        """Obtener un registro por ID en formato value, display_name.

        Este método es genérico y puede ser usado en cualquier ViewSet que herede
        de CustomModelViewSet (que incluye CommonActionsMixin).

        Ejemplo de respuesta:
        {
            "value": 1,
            "display_name": "Descripción del registro"
        }
        """
        # Obtener permiso dinámico
        permission_name = self.get_permission_name()
        permission_classes = [
            get_dynamic_permissions([permission_name], methods=["GET"])
        ]

        # Verificar permisos
        for permission_class in permission_classes:
            if not permission_class().has_permission(request, self):
                return Response(
                    {"detail": "No tiene permisos para realizar esta acción."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Obtener el objeto usando get_queryset() para respetar filtros base
        queryset = self.get_queryset()

        try:
            obj = queryset.get(pk=pk)
        except self.queryset.model.DoesNotExist:
            return Response(
                {"detail": f"No se encontró el registro con ID {pk}."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Usar el serializador de display dinámico (solo value y display_name)
        DisplaySerializer = create_display_serializer(self.queryset.model)
        serializer = DisplaySerializer(obj)

        return Response(serializer.data, status=status.HTTP_200_OK)
