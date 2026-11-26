"""
Semilla idempotente NOM / PRV / PAR en ctp_tipo_comprobante.
"""

from __future__ import annotations

from django.db import transaction

from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_NOM,
    BLOQUE_PAR,
    BLOQUE_PRV,
)
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)

CODIGO_TIPO_NOM = "NOM"
CODIGO_TIPO_PRV = "PRV"
CODIGO_TIPO_PAR = "PAR"

_CODIGO_POR_BLOQUE = {
    BLOQUE_NOM: CODIGO_TIPO_NOM,
    BLOQUE_PRV: CODIGO_TIPO_PRV,
    BLOQUE_PAR: CODIGO_TIPO_PAR,
}

_DEFINICIONES = (
    (
        CODIGO_TIPO_NOM,
        ClaseDocumentoComprobanteChoices.NOMINA_DEVENGOS,
        "Comprobante nómina (devengos y deducciones)",
    ),
    (
        CODIGO_TIPO_PRV,
        ClaseDocumentoComprobanteChoices.NOMINA_PROVISIONES,
        "Comprobante provisiones de nómina",
    ),
    (
        CODIGO_TIPO_PAR,
        ClaseDocumentoComprobanteChoices.NOMINA_PARAFISCALES,
        "Comprobante parafiscales de nómina",
    ),
)


def _manager(using: str | None):
    return TipoComprobante.objects.using(using) if using else TipoComprobante.objects


def codigo_tipo_comprobante_por_bloque(bloque: str) -> str | None:
    return _CODIGO_POR_BLOQUE.get(bloque)


@transaction.atomic
def asegurar_tipos_comprobante_nomina(*, using: str | None = None) -> None:
    """Garantiza tipos activos NOM, PRV y PAR.

    Idempotente.
    """
    manager = _manager(using)
    for codigo, clase, descripcion in _DEFINICIONES:
        manager.update_or_create(
            codigo=codigo,
            defaults={
                "descripcion": descripcion,
                "clase_documento": clase,
                "activo": True,
                "cxc_recibo_de_caja": False,
                "cxp_comprobante_de_egreso": False,
                "pos_recibo_ingreso": False,
                "pos_recibo_egreso": False,
            },
        )


def tipo_comprobante_activo_por_bloque(
    bloque: str,
    *,
    using: str | None = None,
) -> TipoComprobante | None:
    codigo = codigo_tipo_comprobante_por_bloque(bloque)
    if not codigo:
        return None
    asegurar_tipos_comprobante_nomina(using=using)
    manager = _manager(using)
    return manager.filter(codigo=codigo, activo=True).order_by("id").first()
