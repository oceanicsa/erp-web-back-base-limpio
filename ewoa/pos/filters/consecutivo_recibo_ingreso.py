import django_filters

from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso


class PosConsecutivoReciboIngresoFilter(django_filters.FilterSet):
    """Filtros de listado para consecutivos de recibo ingreso por bodega."""

    bodega = django_filters.NumberFilter(field_name="bodega_id")
    consecutivo = django_filters.NumberFilter(field_name="consecutivo")
    consecutivo_min = django_filters.NumberFilter(
        field_name="consecutivo", lookup_expr="gte"
    )
    consecutivo_max = django_filters.NumberFilter(
        field_name="consecutivo", lookup_expr="lte"
    )

    class Meta:
        model = PosConsecutivoReciboIngreso
        fields: list = []
