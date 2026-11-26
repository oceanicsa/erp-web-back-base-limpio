"""
Sincroniza flags de menú facturación (FEP) según modo tienda/restaurante.
"""

from __future__ import annotations

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.pos.constants import TIPO_OPERACION_RESTAURANTE


def aplicar_fep_accesos_rapidos_segun_modo_operacion(
    db_alias: str | None,
    *,
    tipo_operacion: str,
) -> int:
    """Oculta FEP en accesos rápidos si modo restaurante; en retail lo deja visible.

    Returns:
        Número de filas actualizadas (0 o 1 típicamente).
    """
    es_restaurante = (
        tipo_operacion or ""
    ).strip().lower() == TIPO_OPERACION_RESTAURANTE
    qs = TipoDocumento.objects.using(db_alias).filter(
        codigo="FEP",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    return qs.update(mostrar_en_accesos_rapidos_facturacion=not es_restaurante)


__all__ = ("aplicar_fep_accesos_rapidos_segun_modo_operacion",)
