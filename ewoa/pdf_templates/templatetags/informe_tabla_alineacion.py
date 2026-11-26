from django import template

from ewoa.core.utils.informe_tabla_alineacion import (
    alineacion_css_por_tipo,
    clase_css_alineacion,
)

register = template.Library()


@register.filter
def informe_align(tipo: str) -> str:
    """
    Devuelve la alineación CSS de celdas de tabla de informe (siempre left).
    """
    return alineacion_css_por_tipo(tipo or "texto")


@register.filter
def informe_align_class(tipo: str) -> str:
    return clase_css_alineacion(tipo or "texto")
