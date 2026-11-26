"""
Seed de tipos documento maestros (CONK, REM, preset consumo kits).
"""

from __future__ import annotations

import uuid

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import TipoDocumento

CODIGO_CONK = TipoDocumentoConstants.CODIGO_CONSUMO_KITS
CODIGOS_PRESET_KITS = TipoDocumentoConstants.CODIGOS_PRESET_CONSUMO_KITS

# Valores alineados con AJS en poblar_tipos_documento.sql (movimiento salida).
_DEFAULTS_MOVIMIENTO_SALIDA = {
    "cab_req_forma_pago": 0,
    "cab_req_tercero": 0,
    "cab_req_dir_despacho": 0,
    "cab_req_patron_contable": 0,
    "cab_req_documento_externo": 0,
    "cab_req_vendedor": 0,
    "cab_req_inc_bolsa": 0,
    "cab_req_propina": 0,
    "inc_bolsa_cantidad_sugerir": 0,
    "cab_req_flete": 0,
    "cab_req_domicilio": 0,
    "cab_req_orden_de_compra": 0,
    "cab_req_contrato": 0,
    "cab_req_observacion": 1,
    "cab_req_operador_crediticio": 0,
    "det_req_tarifa_iva": 1,
    "det_req_tarifa_impoconsumo": 0,
    "det_req_descuento_porcentaje": 0,
    "det_req_descuento_dinero": 0,
    "det_req_vendedor": 0,
    "det_req_centro_de_costo": 0,
    "det_req_tercero01": 0,
    "det_req_observacion": 0,
    "modo_interfaz_cxc": 0,
    "modo_interfaz_cxp": 0,
    "modo_interfaz_contabilidad": 0,
    "mostrar_tipo_operacion_dian_en_movimiento": False,
}

# Valores alineados con FEP en poblar_tipos_documento.sql (remisión venta).
_DEFAULTS_REMISION_VENTA = {
    "cab_req_forma_pago": 2,
    "cab_req_tercero": 1,
    "cab_req_dir_despacho": 0,
    "cab_req_patron_contable": 0,
    "cab_req_documento_externo": 0,
    "cab_req_vendedor": 1,
    "cab_req_inc_bolsa": 0,
    "cab_req_propina": 0,
    "inc_bolsa_cantidad_sugerir": 0,
    "cab_req_flete": 0,
    "cab_req_domicilio": 0,
    "cab_req_orden_de_compra": 0,
    "cab_req_contrato": 0,
    "cab_req_observacion": 1,
    "cab_req_operador_crediticio": 0,
    "det_req_tarifa_iva": 1,
    "det_req_tarifa_impoconsumo": 1,
    "det_req_descuento_porcentaje": 0,
    "det_req_descuento_dinero": 2,
    "det_req_vendedor": 0,
    "det_req_centro_de_costo": 0,
    "det_req_tercero01": 0,
    "det_req_observacion": 0,
    "modo_interfaz_cxc": 0,
    "modo_interfaz_cxp": 0,
    "modo_interfaz_contabilidad": 0,
    "mostrar_tipo_operacion_dian_en_movimiento": False,
}


def _merge_plantilla(
    data: dict,
    plantilla: TipoDocumento | None,
    *,
    skip: tuple[str, ...] = ("id", "kit_tipo_documento"),
) -> dict:
    if plantilla is None:
        return data
    for field in plantilla._meta.fields:
        name = field.name
        if name in data or name in skip:
            continue
        if field.many_to_many or field.one_to_many:
            continue
        data[name] = getattr(plantilla, name)
    return data


def ensure_consumo_kits_tipos_documento() -> None:
    """Fallback si CONK/REM no vinieron del seed SQL: crea faltantes y enlaza FEP/REM.

    Idempotente: no pisa configuración del tenant (solo enlaza si
    kit_tipo_documento aún es NULL). Varios documentos de venta pueden
    compartir el mismo CONK.
    """
    plantilla_salida = (
        TipoDocumento.objects.filter(codigo="AJS").first()
        or TipoDocumento.objects.filter(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO
        ).first()
    )
    conk_defaults = {
        **_DEFAULTS_MOVIMIENTO_SALIDA,
        "uuid": uuid.UUID("7b4a045d-4a0e-4de6-9490-cc2cb9f2f00d"),
        "descripcion": "Consumo Kits",
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "activo": True,
        "clase_documento": TipoDocumentoConstants.CLASE_MOVIMIENTO,
        "afecta_inventario": True,
        "requiere_cantidad": True,
        "toma_costo_promedio": True,
        "control_precio_venta": False,
        "es_documento_electronico": False,
        "kit_generar_consumo": False,
    }
    conk_defaults = _merge_plantilla(conk_defaults, plantilla_salida)
    conk, _ = TipoDocumento.objects.get_or_create(
        codigo=CODIGO_CONK,
        defaults=conk_defaults,
    )

    if not TipoDocumento.objects.filter(codigo="REM").exists():
        fep = TipoDocumento.objects.filter(codigo="FEP").first()
        rem_data = {
            **_DEFAULTS_REMISION_VENTA,
            "uuid": uuid.UUID("7b4a045d-4a0e-4de6-9490-cc2cb9f2f00e"),
            "codigo": "REM",
            "descripcion": "Remisión Venta",
            "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
            "activo": True,
            "clase_documento": TipoDocumentoConstants.CLASE_REMISION_VENTA,
            "afecta_inventario": True,
            "requiere_cantidad": True,
            "toma_costo_promedio": True,
            "control_precio_venta": True,
            "es_documento_electronico": False,
            "kit_generar_consumo": True,
            "kit_tipo_documento": conk,
        }
        rem_data = _merge_plantilla(
            rem_data,
            fep,
            skip=(
                "id",
                "codigo",
                "descripcion",
                "clase_documento",
                "kit_tipo_documento",
            ),
        )
        TipoDocumento.objects.create(**rem_data)

    # Solo maestros FEP/REM y solo si aún no tienen tipo de consumo configurado.
    TipoDocumento.objects.filter(
        codigo__in=CODIGOS_PRESET_KITS,
        activo=True,
        kit_tipo_documento__isnull=True,
    ).update(
        kit_generar_consumo=True,
        kit_tipo_documento=conk,
    )
