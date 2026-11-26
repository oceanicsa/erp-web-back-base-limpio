"""Filtros de template personalizados para formateo de números.

Este módulo expone la función formato_colombiano como filtro de template Django. La
lógica de formateo está centralizada en ewoa.utils.formatters.
"""

from datetime import date, datetime
from typing import Any, Optional

from django import template
from django.utils import timezone

from ewoa.utils.empresa_identificacion import etiqueta_identificacion_empresa
from ewoa.utils.formatters import formato_colombiano as _formato_colombiano
from ewoa.utils.formatters import formato_nit_colombiano as _formato_nit_colombiano
from ewoa.utils.offline_idempotency_observaciones import (
    observaciones_para_impresion as _observaciones_para_impresion,
)

register = template.Library()


@register.filter(name="formato_colombiano")
def formato_colombiano(value, decimales=2):
    """Formatea un número en formato colombiano: 1.234.567,89.

    Args:
        value: Número a formatear (int, float, Decimal, str)
        decimales: Número de decimales a mostrar (default: 2)

    Returns:
        String formateado en formato colombiano

    Example:
        {{ documento.tot_gran_total|formato_colombiano }}
        {{ item.precio_unitario|formato_colombiano:6 }}
    """
    return _formato_colombiano(value, decimales)


@register.filter(name="formato_nit")
def formato_nit(value):
    """NIT con separador de miles (punto).

    Ver ``formato_nit_colombiano`` en ``ewoa.utils.formatters``.

    Example:
        {{ empresa.nit|default:"N/A"|formato_nit }}
    """
    return _formato_nit_colombiano(value)


@register.filter(name="formato_fecha_impresion")
def formato_fecha_impresion(value: Optional[Any] = None) -> str:
    """Fecha/hora de generación como en exportar tablas (pais.imprimir): ``03/08/2026
    10:53:55 AM``.

    Acepta datetime, date, ISO string o None (usa ahora en zona local).
    """
    dt: datetime
    if value is None or value == "":
        dt = timezone.localtime()
    elif isinstance(value, datetime):
        dt = value
        if timezone.is_aware(dt):
            dt = timezone.localtime(dt)
    elif isinstance(value, date):
        dt = datetime.combine(value, datetime.min.time())
    elif isinstance(value, str):
        raw = value.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return value
        if timezone.is_aware(dt):
            dt = timezone.localtime(dt)
    else:
        dt = timezone.localtime()
    return dt.strftime("%d/%m/%Y %I:%M:%S %p")


@register.filter(name="observaciones_impresion")
def observaciones_impresion(value):
    """
    Oculta marcadores offline en PDF/impresiones.
    """
    return _observaciones_para_impresion(value)


@register.filter(name="etiqueta_nit_empresa")
def etiqueta_nit_empresa(empresa) -> str:
    """Etiqueta visual del identificador de la empresa (NIT o CC).

    Acepta dict de impresión (``nit_etiqueta`` / ``tipo_persona``) u objeto
    ``SuscriptorEmpresa``.
    """
    if empresa is None:
        return "NIT"
    if isinstance(empresa, dict):
        pref = empresa.get("nit_etiqueta")
        if pref:
            return str(pref)
        return etiqueta_identificacion_empresa(empresa.get("tipo_persona"))
    return etiqueta_identificacion_empresa(getattr(empresa, "tipo_persona", None))
