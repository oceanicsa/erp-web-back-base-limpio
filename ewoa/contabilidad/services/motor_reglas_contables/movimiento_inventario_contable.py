"""Contabilidad de movimientos E/S (clase 10) y kits en producción."""

from __future__ import annotations

import re

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    clase_documento_cuenta_tipo_inventario,
    naturaleza_inventario_por_clase,
)
from ewoa.contabilidad.services.motor_reglas_contables.kit_inventario_costo import (
    linea_kit_con_documento_consumo,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem, OrigenChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices

_MOV = TipoDocumentoConstants.CLASE_MOVIMIENTO
_FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
_FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA


def documento_movimiento_solo_inventario(documento: Documento) -> bool:
    """Movimiento sin forma de pago: asiento solo por capas de inventario."""
    tipo = documento.tipo_de_documento
    if int(tipo.clase_documento) != _MOV:
        return False
    if int(tipo.cab_req_forma_pago) != CabReqFormaPagoChoices.NO:
        return False
    if documento.forma_de_pago_id:
        return False
    return not documento.documentos_pagos.exists()


def clase_parametrizacion_tipo_inventario(tipo) -> int:
    """PUC tipo inventario: entrada movimiento hereda FC; salida hereda FV."""
    clase = int(tipo.clase_documento)
    if clase != _MOV:
        return clase_documento_cuenta_tipo_inventario(clase)
    if tipo.naturaleza == TipoDocumentoConstants.NATURALEZA_ENTRADA:
        return _FC
    if tipo.naturaleza == TipoDocumentoConstants.NATURALEZA_SALIDA:
        return _FV
    raise ValueError(f"Movimiento sin naturaleza E/S: {tipo.naturaleza!r}")


def _es_produccion_entrada_movimiento(tipo) -> bool:
    return int(tipo.clase_documento) == _MOV and (
        tipo.naturaleza == TipoDocumentoConstants.NATURALEZA_ENTRADA
    )


def aplica_inventario_costo_linea_kit(documento: Documento, item: DocumentoItem) -> bool:
    if not linea_kit_con_documento_consumo(documento, item):
        return True
    tipo = documento.tipo_de_documento
    if _es_produccion_entrada_movimiento(tipo):
        return True
    return False


def aplica_ingreso_impuestos_linea(documento: Documento, item: DocumentoItem) -> bool:
    if linea_kit_con_documento_consumo(documento, item):
        tipo = documento.tipo_de_documento
        if _es_produccion_entrada_movimiento(tipo):
            return False
    return True


def _empresa_id_desde_documento(documento: Documento) -> int | None:
    user = getattr(documento, "usuario", None)
    eid = getattr(user, "empresa_id", None) if user is not None else None
    if eid:
        return int(eid)
    from ewoa.core.middleware import get_current_db_name, get_current_empresa

    empresa = get_current_empresa()
    if empresa is not None:
        return int(empresa.pk)
    db = get_current_db_name() or ""
    if db.startswith("empresa_"):
        try:
            return int(db.split("_", 1)[1])
        except ValueError:
            return None
    return None


def _tercero_id_por_nit_empresa(nit_raw: str) -> int | None:
    from ewoa.common.models.tercero import Tercero

    nit = str(nit_raw or "").strip()
    if not nit:
        return None
    candidatos = [nit]
    digits = re.sub(r"\D", "", nit)
    if digits and digits not in candidatos:
        candidatos.append(digits)
    if digits and not digits.startswith("900"):
        candidatos.append(f"900{digits}")
    for ident in candidatos:
        tercero = Tercero.objects.filter(identificacion=ident, activo=True).first()
        if tercero is not None:
            return tercero.pk
    if digits:
        tercero = (
            Tercero.objects.filter(identificacion__endswith=digits, activo=True)
            .order_by("id")
            .first()
        )
        if tercero is not None:
            return tercero.pk
    return None


def tercero_id_fallback_nit_empresa(documento: Documento) -> int | None:
    """PRO/AJS sin tercero en cabecera: tercero con NIT de la empresa (tenant)."""
    empresa_id = _empresa_id_desde_documento(documento)
    if not empresa_id:
        return None
    try:
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        empresa = (
            SuscriptorEmpresa.objects.using("default")
            .filter(pk=empresa_id)
            .only("nit")
            .first()
        )
        nit = str(empresa.nit or "").strip() if empresa else ""
        return _tercero_id_por_nit_empresa(nit)
    except Exception:
        return None


def naturaleza_inventario_item(ctx, item: DocumentoItem) -> str:
    """Explosión CONK siempre sale de inventario; movimiento E/S por tipo doc."""
    if item.origen_movimiento == OrigenChoices.EXPLOSION_KIT:
        return DebitoCreditoChoices.CREDITO
    tipo = ctx.documento.tipo_de_documento
    if int(tipo.clase_documento) == _MOV:
        if tipo.naturaleza == TipoDocumentoConstants.NATURALEZA_ENTRADA:
            return DebitoCreditoChoices.DEBITO
        if tipo.naturaleza == TipoDocumentoConstants.NATURALEZA_SALIDA:
            return DebitoCreditoChoices.CREDITO
    return naturaleza_inventario_por_clase(ctx.clase_documento)
