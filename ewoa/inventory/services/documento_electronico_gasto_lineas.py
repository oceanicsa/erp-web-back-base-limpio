"""
Líneas de gasto como ítems proxy para facturación electrónica Faclatam.
"""

# pylint: disable=protected-access

from decimal import Decimal
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, List

from ewoa.inventory.constants.documento_electronico_constants import DocumentoInfo
from ewoa.inventory.models.gasto_documento import GastoDocumento

if TYPE_CHECKING:
    from ewoa.inventory.services.documento_electronico_services import (
        DocumentoElectronicoService,
    )


def documento_tiene_detalle_para_envio(documento_obj, items_qs) -> bool:
    if documento_obj.es_detalle_gasto:
        return GastoDocumento.objects.filter(documento_id=documento_obj.id).exists()
    return items_qs.exists()


def gastos_documento_queryset(service: "DocumentoElectronicoService"):
    return (
        GastoDocumento.objects.using(service._get_db())
        .filter(documento_id=service.documento.id)
        .select_related("gasto", "impuesto_iva")
        .order_by("id")
    )


def proxy_item_desde_linea_gasto(linea) -> Any:
    """
    Adapta una línea de gasto al contrato de ítem para Faclatam.
    """
    base = linea.valor_base or Decimal("0")
    obs = (linea.observacion or "").strip()
    gasto = linea.gasto
    nombre = (getattr(gasto, "nombre", None) or "Gasto").strip()
    descripcion = f"{nombre} — {obs}" if obs else nombre
    codigo = (getattr(gasto, "codigo", None) or "GASTO").strip()
    und_dian = SimpleNamespace(faclatam_id=DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM)
    unidad = SimpleNamespace(dian_unidad=und_dian, codigo="UND")
    producto = SimpleNamespace(
        id=linea.gasto_id,
        codigo=codigo,
        descripcion=descripcion,
        unidad_medida=unidad,
        producto_precio=SimpleNamespace(all=lambda: []),
    )
    ibua_val = linea.valor_ibua or Decimal("0")
    consumo = linea.valor_consumo or Decimal("0")
    return SimpleNamespace(
        producto=producto,
        producto_id=linea.gasto_id,
        cantidad=Decimal("1"),
        precio_unitario=base,
        precio_total=base,
        tot_base=base,
        tot_descuento=Decimal("0"),
        tot_valor_iva=linea.valor_iva or Decimal("0"),
        tot_valor_inc=consumo,
        tot_base_inc=base if consumo > 0 else Decimal("0"),
        impuesto_iva_porcentaje=linea.porcentaje_iva or Decimal("0"),
        impuesto_inc_porcentaje=linea.porcentaje_consumo or Decimal("0"),
        icui_valor=linea.valor_icui or Decimal("0"),
        icui_tarifa=linea.porcentaje_icui or Decimal("0"),
        ibua_valor=ibua_val,
        ibua_tarifa=ibua_val if ibua_val > 0 else None,
        licor_valor=None,
        cigarrillo_valor=None,
        observaciones=obs[:500],
    )


def items_para_facturacion_electronica(
    service: "DocumentoElectronicoService",
) -> List[Any]:
    if service.documento.es_detalle_gasto:
        return [
            proxy_item_desde_linea_gasto(linea)
            for linea in gastos_documento_queryset(service)
        ]
    return list(service._get_documentos_items_queryset())
