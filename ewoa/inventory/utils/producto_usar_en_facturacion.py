"""Reglas de «Usar en facturación» según clase de documento."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from django.db.models import Q, QuerySet

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

if TYPE_CHECKING:
    from ewoa.inventory.models.productos import Producto


def parse_clase_documento_param(raw: Any) -> Optional[int]:
    """Convierte query param ``clase_documento`` a entero o None."""
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def clase_documento_requiere_usar_en_facturacion(
    clase_documento: Optional[int],
) -> bool:
    """Solo FV, NC FV y ND FV exigen producto con usar_en_facturacion=True."""
    if clase_documento is None:
        return False
    return int(clase_documento) in TipoDocumentoConstants.get_clases_venta()


def aplicar_filtro_usar_en_facturacion_queryset(
    queryset: QuerySet,
    clase_documento: Optional[int],
) -> QuerySet:
    if clase_documento_requiere_usar_en_facturacion(clase_documento):
        return queryset.filter(usar_en_facturacion=True).filter(
            Q(grupo__isnull=True) | Q(grupo__usar_en_facturacion=True)
        )
    return queryset


def aplicar_filtro_grupo_usar_en_facturacion_queryset(
    queryset: QuerySet,
    clase_documento: Optional[int],
) -> QuerySet:
    if clase_documento_requiere_usar_en_facturacion(clase_documento):
        return queryset.filter(usar_en_facturacion=True)
    return queryset


def q_producto_habilitado_usar_en_facturacion() -> Q:
    """Producto y grupo (si existe) con «Usar en facturación» activo."""
    return Q(usar_en_facturacion=True) & (
        Q(grupo__isnull=True) | Q(grupo__usar_en_facturacion=True)
    )


def aplicar_filtro_usar_en_facturacion_en_catalogo(
    queryset: QuerySet,
    *,
    exigir: bool,
) -> QuerySet:
    """Mismo criterio que por clase FV/NC/ND FV, usado por catálogo POS."""
    if not exigir:
        return queryset
    return queryset.filter(q_producto_habilitado_usar_en_facturacion())


def producto_habilitado_para_tienda_virtual(producto: "Producto") -> bool:
    if not producto.activo or not producto.usar_en_facturacion:
        return False
    grupo = getattr(producto, "grupo", None)
    if grupo is not None and not grupo.usar_en_facturacion:
        return False
    return True


def validar_producto_usar_en_facturacion_en_documento(
    producto: "Producto",
    clase_documento: Optional[int],
) -> None:
    from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError

    if not clase_documento_requiere_usar_en_facturacion(clase_documento):
        return
    if not producto.usar_en_facturacion:
        raise DocumentoItemCreateError(
            mensaje="El producto no está habilitado para facturación",
            solucion=(
                "Active «Usar en facturación» en el producto "
                "o seleccione otro ítem."
            ),
        )
    grupo = getattr(producto, "grupo", None)
    if grupo is not None and not grupo.usar_en_facturacion:
        raise DocumentoItemCreateError(
            mensaje="El grupo del producto no está habilitado para facturación",
            solucion=(
                "Active «Usar en facturación» en el grupo "
                "o seleccione otro ítem."
            ),
        )
