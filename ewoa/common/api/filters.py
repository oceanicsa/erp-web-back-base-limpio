"""Filtros DRF para modelos de la app common."""

from django_filters import BooleanFilter, NumberFilter
from django_filters import rest_framework as filters

from ewoa.common.models.tercero import Tercero


class TerceroFilter(filters.FilterSet):
    """Filtros para el listado de terceros (búsqueda avanzada)."""

    tipo_identificacion = NumberFilter(
        field_name="tipo_identificacion",
        lookup_expr="exact",
        label="Tipo de identificación (ID)",
    )
    ciudad = NumberFilter(field_name="ciudad", lookup_expr="exact", label="Ciudad (ID)")
    es_cliente = BooleanFilter(
        field_name="es_cliente", lookup_expr="exact", label="Es cliente"
    )
    es_proveedor = BooleanFilter(
        field_name="es_proveedor", lookup_expr="exact", label="Es proveedor"
    )
    activo = BooleanFilter(field_name="activo", lookup_expr="exact", label="Activo")

    class Meta:
        model = Tercero
        fields = [
            "tipo_identificacion",
            "ciudad",
            "es_cliente",
            "es_proveedor",
            "activo",
        ]
