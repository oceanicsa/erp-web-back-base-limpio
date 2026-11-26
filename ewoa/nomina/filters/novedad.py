"""Filtros para listado de novedades de nómina."""

from django_filters import DateFilter
from django_filters import rest_framework as filters

from ewoa.nomina.models import NominaNovedad


class NominaNovedadFilter(filters.FilterSet):
    """Filtros CRUD; el rango de pantalla usa el mismo cruce que PILA."""

    periodo_inicio = DateFilter(method="filter_interseccion_periodo")
    periodo_fin = DateFilter(method="filter_interseccion_periodo")
    fecha_desde = DateFilter(field_name="fecha_fin", lookup_expr="gte")
    fecha_hasta = DateFilter(field_name="fecha_inicio", lookup_expr="lte")

    class Meta:
        model = NominaNovedad
        fields = ["empleado", "concepto", "fecha_inicio", "fecha_fin"]

    def filter_interseccion_periodo(self, queryset, name, value):
        del name, value
        raw_inicio = self.data.get("periodo_inicio")
        raw_fin = self.data.get("periodo_fin")
        if not raw_inicio or not raw_fin:
            return queryset
        return queryset.filter(
            fecha_inicio__lte=raw_fin,
            fecha_fin__gte=raw_inicio,
        )
