"""Filtros para los modelos de la app core."""

from django.db.models import Q
from django_filters import CharFilter
from django_filters import rest_framework as filters

from ..models import Tercero


class TerceroFilter(filters.FilterSet):
    q = CharFilter(method="search", label="Search")

    class Meta:
        model = Tercero
        fields = ("q",)

    def search(self, qs, name, value):
        return qs.filter(Q(codigo__icontains=value) | Q(descripcion__icontains=value))
