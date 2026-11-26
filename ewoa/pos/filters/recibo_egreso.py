import django_filters

from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso


class PosReciboEgresoFilter(django_filters.FilterSet):
    """Filtros de listado (fecha, bodega, número, tercero, vendedor, forma de pago, anulado)."""

    fecha_desde = django_filters.DateFilter(field_name="fecha", lookup_expr="gte")
    fecha_hasta = django_filters.DateFilter(field_name="fecha", lookup_expr="lte")
    fecha_inicial = django_filters.DateFilter(field_name="fecha", lookup_expr="gte")
    fecha_final = django_filters.DateFilter(field_name="fecha", lookup_expr="lte")
    bodega = django_filters.NumberFilter(field_name="bodega_id")
    numero = django_filters.NumberFilter(field_name="numero")
    tercero = django_filters.NumberFilter(field_name="tercero_id")
    vendedor = django_filters.NumberFilter(field_name="vendedor_id")
    forma_de_pago = django_filters.NumberFilter(field_name="forma_de_pago_id")
    anulado = django_filters.BooleanFilter(field_name="anulado")

    class Meta:
        model = PosReciboEgreso
        fields: list = []
