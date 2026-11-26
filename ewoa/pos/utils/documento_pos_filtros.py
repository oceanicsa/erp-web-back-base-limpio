"""
Filtros de documentos originados en POS (cuadre de caja, cierre de día).

Criterio POS (touch):
- Tipos FV activos (como informes POS); opcional ``tipos_doc`` para acotar.
- Ítems en la bodega de la caja.
- ``mesa_id`` asignada (touch siempre abre mesa; facturación no).
- ``fecha == fecha_cierre``: facturas del touch alinean ambas; facturación conserva
  otra ``fecha`` y solo hereda ``fecha_cierre`` del turno al pagar.
"""

from __future__ import annotations

from datetime import date

from django.db.models import F, Q

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.pos.services.proceso_diario_operacion_service import (
    ProcesoDiarioOperacionService,
)
from ewoa.pos.utils.fecha_operativa import q_fecha_operativa_documento

_CLASES_NOTA_VENTA = (
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
)


def obtener_tipo_documento_pos_id() -> int | None:
    """Tipo FV por defecto al facturar en POS (configuración general)."""
    raw = ConfiguracionGeneral.get_int("pos_tipo_documento", default=0) or 0
    return int(raw) if raw > 0 else None


def obtener_tipos_doc_fv_activos_pos() -> tuple[int, ...]:
    """Todos los tipos activos de factura de venta (filtros cuadre/cierre/informes)."""
    return tuple(
        TipoDocumento.objects.filter(
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        .order_by("id")
        .values_list("id", flat=True)
    )


def q_documento_tiene_items_en_bodega(
    bodega_id: int, *, field_prefix: str = ""
) -> Q:
    p = field_prefix
    return Q(**{f"{p}documentos_items__bodega_id": bodega_id})


def q_documento_tiene_mesa_pos(*, field_prefix: str = "") -> Q:
    """Touch POS siempre crea el pedido sobre una mesa."""
    p = field_prefix
    return Q(**{f"{p}mesa_id__isnull": False})


def q_fecha_documento_es_dia_pos_touch(*, field_prefix: str = "") -> Q:
    """Touch POS: ``fecha`` calendario coincide con ``fecha_cierre`` operativa."""
    p = field_prefix
    return Q(**{f"{p}fecha_cierre__isnull": False}) & Q(
        **{f"{p}fecha": F(f"{p}fecha_cierre")}
    )


def _q_tipo_factura_venta(
    *,
    field_prefix: str = "",
    tipos_doc: tuple[int, ...] | None = None,
) -> Q:
    p = field_prefix
    if tipos_doc:
        return Q(**{f"{p}tipo_de_documento_id__in": tipos_doc})
    todos_fv = obtener_tipos_doc_fv_activos_pos()
    if todos_fv:
        return Q(**{f"{p}tipo_de_documento_id__in": todos_fv})
    return Q(
        **{
            f"{p}tipo_de_documento__clase_documento": (
                TipoDocumentoConstants.CLASE_FACTURA_VENTA
            ),
        }
    )


def q_factura_venta_en_bodega(
    *,
    bodega_id: int,
    field_prefix: str = "",
    tipos_doc: tuple[int, ...] | None = None,
) -> Q:
    """FV con ítems en la bodega (formulario facturación o touch)."""
    p = field_prefix
    return _q_tipo_factura_venta(field_prefix=p, tipos_doc=tipos_doc) & (
        q_documento_tiene_items_en_bodega(bodega_id, field_prefix=p)
    )


def q_factura_venta_pos(
    *,
    bodega_id: int,
    field_prefix: str = "",
    tipos_doc: tuple[int, ...] | None = None,
) -> Q:
    """FV originada en touch POS (tipo, bodega ítems y fecha alineada)."""
    p = field_prefix
    return (
        _q_tipo_factura_venta(field_prefix=p, tipos_doc=tipos_doc)
        & q_documento_tiene_items_en_bodega(bodega_id, field_prefix=p)
        & q_documento_tiene_mesa_pos(field_prefix=p)
        & q_fecha_documento_es_dia_pos_touch(field_prefix=p)
    )


def q_factura_venta_cuadre(
    *,
    bodega_id: int,
    field_prefix: str = "",
    tipos_doc: tuple[int, ...] | None = None,
) -> Q:
    """
    FV incluida en cuadre/tirilla.

    Con proceso diario unificado: cualquier FV de la bodega del turno.
    Sin flag: solo touch POS (mesa + fecha alineada).
    """
    if ProcesoDiarioOperacionService.usa_proceso_diario():
        return q_factura_venta_en_bodega(
            bodega_id=bodega_id,
            field_prefix=field_prefix,
            tipos_doc=tipos_doc,
        )
    return q_factura_venta_pos(
        bodega_id=bodega_id,
        field_prefix=field_prefix,
        tipos_doc=tipos_doc,
    )


def q_nota_venta_pos_con_origen_pos(
    *,
    bodega_id: int,
    field_prefix: str = "",
    tipos_doc: tuple[int, ...] | None = None,
) -> Q:
    """NC/ND con factura origen POS (sin filtrar prefijo ni estado de pago).

    No exige ``cab_req_forma_pago`` en el tipo NC/ND: en catálogo maestro suelen
    ser ``SI_UNICO`` (p. ej. NCV/NDV), no ``SI_MULTIPLE`` como la FV POS.
    La bodega se valida en la FV origen (mesa + ítems POS).
    """
    p = field_prefix
    return (
        Q(**{f"{p}tipo_de_documento__clase_documento__in": _CLASES_NOTA_VENTA})
        & Q(**{f"{p}factura_origen__isnull": False})
        & Q(**{f"{p}anulado": False})
        & q_factura_venta_cuadre(
            bodega_id=bodega_id,
            field_prefix=f"{p}factura_origen__",
            tipos_doc=tipos_doc,
        )
    )


def q_nota_venta_pos_pagada(
    *,
    bodega_id: int,
    field_prefix: str = "",
    tipos_doc: tuple[int, ...] | None = None,
) -> Q:
    """NC/ND pagadas con origen POS (afectan caja / formas de pago)."""
    p = field_prefix
    return q_nota_venta_pos_con_origen_pos(
        bodega_id=bodega_id,
        field_prefix=p,
        tipos_doc=tipos_doc,
    ) & Q(**{f"{p}estado_pago": EstadoPagoChoices.PAGADO})


def q_cuadre_pos_fecha_y_documento(
    fecha_d: date,
    *,
    prefijo_caja: str,
    bodega_id: int,
    field_prefix: str = "",
    solo_notas_pagadas: bool = False,
    incluir_notas_por_fv_origen: bool = True,
    tipos_doc: tuple[int, ...] | None = None,
) -> Q:
    """
    Documentos del cuadre POS en un día operativo.

    FV POS: fecha con prefijo de caja (p. ej. ``01``).
    NC/ND: prefijo propio de resolución; además pueden figurar por FV origen del
    día aunque su ``fecha`` sea posterior (NC emitida después del turno).
    """
    p = field_prefix
    pref = (prefijo_caja or "").strip() or None
    q_fv = Q(
        q_fecha_operativa_documento(fecha_d, prefijo=pref, field_prefix=p),
        q_factura_venta_cuadre(
            bodega_id=bodega_id, field_prefix=p, tipos_doc=tipos_doc
        ),
    )
    q_nota = q_nota_venta_pos_con_origen_pos(
        bodega_id=bodega_id,
        field_prefix=p,
        tipos_doc=tipos_doc,
    )
    if solo_notas_pagadas:
        q_nota &= Q(**{f"{p}estado_pago": EstadoPagoChoices.PAGADO})
    q_notas_dia_propio = Q(
        q_fecha_operativa_documento(fecha_d, prefijo=None, field_prefix=p),
        q_nota,
    )
    ramas = [q_fv, q_notas_dia_propio]
    if incluir_notas_por_fv_origen:
        ramas.append(
            Q(
                q_nota,
                q_fecha_operativa_documento(
                    fecha_d, prefijo=pref, field_prefix=f"{p}factura_origen__"
                ),
            )
        )
    q = ramas[0]
    for rama in ramas[1:]:
        q |= rama
    return q


def q_documentos_operativos_cuadre_pos(*, bodega_id: int, field_prefix: str = "") -> Q:
    """FV POS (cualquier estado) + NC/ND POS pagadas con origen POS."""
    return q_factura_venta_cuadre(
        bodega_id=bodega_id, field_prefix=field_prefix
    ) | q_nota_venta_pos_pagada(bodega_id=bodega_id, field_prefix=field_prefix)


def etiqueta_clase_documento_cuadre(clase_documento: int) -> str:
    if clase_documento == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
        return "Nota crédito"
    if clase_documento == TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA:
        return "Nota débito"
    return "Factura"
