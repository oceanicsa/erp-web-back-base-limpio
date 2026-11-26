"""
Filtros Q reutilizables para búsqueda de productos.
"""

from django.db.models import Q

from ewoa.core.utils.busqueda_texto import normalizar_texto_busqueda, tokenizar_busqueda


def q_busqueda_producto_texto(texto: str) -> Q:
    """
    Prefiltro amplio; el filtrado fino va en producto_instancia_coincide.
    """
    termino = (texto or "").strip()
    if not termino:
        return Q()
    tokens = tokenizar_busqueda(termino)
    primero = tokens[0] if tokens else normalizar_texto_busqueda(termino)
    return (
        Q(codigo__icontains=primero)
        | Q(descripcion__icontains=primero)
        | Q(referencia__icontains=primero)
        | Q(producto_codigo_barra__codigo_barra__icontains=primero)
    )
