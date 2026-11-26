# Archivo para vistas base personalizadas

import logging

from django.forms.models import model_to_dict
from django_filters import rest_framework as rf_filters
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.core.api.serializers import TablaGenericaSerializer
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.models.referencias_y_items import TablaGenerica
from ewoa.core.utils.viewsets import DeleteMixin

LOGGER = logging.getLogger(__name__)


class CustomPageNumberPagination(PageNumberPagination):
    """Paginación personalizada para todas las aplicaciones"""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 1000


class MixinOptionalFields(viewsets.GenericViewSet):
    """Mixin para campos opcionales adicionales"""

    modelos_adicionales = []

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if "modelos_adicionales" in kwargs:
            self.modelos_adicionales = kwargs["modelos_adicionales"]

    def options(self, request, *args, **kwargs):
        campos_options = super().options(request, *args, **kwargs)
        modelos_adicionales_diccionarios = {}
        for modelo in self.modelos_adicionales:
            objeto_modelo = modelo.objects.all()
            diccionario_modelo = []
            for objeto in objeto_modelo:
                objeto_dict = model_to_dict(
                    objeto, exclude=[field.name for field in objeto._meta.many_to_many]
                )
                objeto_dict["value"] = objeto.id
                objeto_dict["display_name"] = f"{objeto.codigo} - {objeto.descripcion}"
                diccionario_modelo.append(objeto_dict)
            modelos_adicionales_diccionarios[modelo.__name__] = diccionario_modelo
        campos_options.data["additional_fields"] = modelos_adicionales_diccionarios
        return campos_options


class FilteredModelReadViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet base para solo lectura con filtros"""

    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination


class BaseReadOnlyViewSet(SearchableMixin, FilteredModelReadViewSet):

    search_fields = ["codigo", "descripcion"]

    class Meta:
        abstract = True


class TablaGenericaViewSet(DeleteMixin, viewsets.ModelViewSet):
    """Viewset para el modelo TablaGenerica."""

    serializer_class = TablaGenericaSerializer
    queryset = TablaGenerica.objects.all()
