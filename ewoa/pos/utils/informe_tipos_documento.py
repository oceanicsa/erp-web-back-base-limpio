"""Parámetro ``tipos_doc`` compartido para informes POS (solo factura de venta)."""

from __future__ import annotations

from typing import List, Optional

from django.db.models import Q
from django.http import QueryDict

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.pos.errors.errores_control_diario import PosControlDiarioDatosError
from ewoa.pos.utils.documento_pos_filtros import obtener_tipos_doc_fv_activos_pos


def parse_id_list_from_query(qp: QueryDict, name: str) -> List[int]:
    seen: set[int] = set()
    out: List[int] = []
    for raw in qp.getlist(name):
        for part in str(raw).split(","):
            part = part.strip()
            if not part:
                continue
            try:
                i = int(part)
            except (ValueError, TypeError):
                continue
            if i not in seen:
                seen.add(i)
                out.append(i)
    return out


def parse_tipos_doc_param(qp: QueryDict) -> Optional[tuple[int, ...]]:
    tipos = tuple(parse_id_list_from_query(qp, "tipos_doc"))
    return tipos or None


def validar_tipos_doc_informe_pos(tipos: tuple[int, ...]) -> tuple[int, ...]:
    ids_ok = set(
        TipoDocumento.objects.filter(
            id__in=tipos,
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        ).values_list("id", flat=True)
    )
    if len(ids_ok) != len(set(tipos)):
        raise PosControlDiarioDatosError(
            mensaje="Algún tipo de documento no es válido para el informe POS.",
            campo="tipos_doc",
            solucion="Seleccione tipos activos de factura de venta.",
        )
    return tipos


def validar_tipos_doc_historial_movimientos(tipos: tuple[int, ...]) -> tuple[int, ...]:
    """Historial diseño B: cualquier tipo activo (FV, NCV, compras, movimientos, etc.)."""
    ids_ok = set(
        TipoDocumento.objects.filter(id__in=tipos, activo=True).values_list(
            "id", flat=True
        )
    )
    if len(ids_ok) != len(set(tipos)):
        raise PosControlDiarioDatosError(
            mensaje="Algún tipo de documento no es válido para el historial.",
            campo="tipos_doc",
            solucion="Seleccione tipos de documento activos.",
        )
    return tipos


def resolver_tipos_doc_informe_pos(
    tipos_param: Optional[tuple[int, ...]],
) -> Optional[tuple[int, ...]]:
    if tipos_param:
        return tipos_param
    tipos = obtener_tipos_doc_fv_activos_pos()
    return tipos if tipos else None


def tipos_doc_desde_peticion(qp: QueryDict) -> Optional[tuple[int, ...]]:
    tipos_param = parse_tipos_doc_param(qp)
    if tipos_param:
        tipos_param = validar_tipos_doc_informe_pos(tipos_param)
    return resolver_tipos_doc_informe_pos(tipos_param)


def tipos_doc_desde_peticion_historial_movimientos(
    qp: QueryDict,
) -> Optional[tuple[int, ...]]:
    tipos_param = parse_tipos_doc_param(qp)
    if tipos_param:
        tipos_param = validar_tipos_doc_historial_movimientos(tipos_param)
    return resolver_tipos_doc_informe_pos(tipos_param)


def q_filtro_tipo_documento_fv_informe(
    tipos: Optional[tuple[int, ...]], *, field_prefix: str = ""
) -> Q:
    if not tipos:
        return Q()
    p = field_prefix
    return Q(**{f"{p}tipo_de_documento_id__in": tipos})


def q_filtro_nc_origen_fv_informe(
    tipos: Optional[tuple[int, ...]], *, field_prefix: str = ""
) -> Q:
    """NC cuyo documento origen pertenece a los tipos FV del informe."""
    if not tipos:
        return Q()
    p = field_prefix
    return Q(**{f"{p}documento__factura_origen__tipo_de_documento_id__in": tipos})
