"""Utilidades compartidas para pruebas de cierre contable."""

from uuid import uuid4

from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory


def obtener_o_crear_tipo_comprobante_cierre() -> TipoComprobante:
    tipo = (
        TipoComprobante.objects.filter(
            clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
            activo=True,
        )
        .order_by("id")
        .first()
    )
    if tipo is not None:
        return tipo
    return TipoComprobanteFactory(
        codigo=f"C{uuid4().hex[:8]}",
        descripcion="Cierre anual prueba",
        clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
        activo=True,
    )
