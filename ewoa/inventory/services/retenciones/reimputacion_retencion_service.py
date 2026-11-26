# -*- coding: utf-8 -*-
"""
Paso 3 — reimputar retención en el documento contable existente.

No recalcula tarifas (eso es inventory). Toma totales de cabecera y regenera
en el CT solo capas ``retencion`` + ``forma_pago`` (neta = bruto − retenciones).
Requiere periodo abierto y asiento previo. No toca IVA / proceso / gasto / AF.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db.models import Max

from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.services.documento_ct_service import recalcular_totales_documento
from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (
    preparar_contexto,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    generar_lineas_forma_pago_desde_contexto,
    validar_forma_pago,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    CAPA_MOTOR_FORMA_PAGO,
    CAPA_MOTOR_RETENCION,
)
from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
    ajustar_lineas_forma_pago_por_retenciones,
    generar_lineas_retenciones_desde_contexto,
    validar_retenciones,
)
from ewoa.core.tenant_transaction import atomic_tenant_from_context
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.services.retenciones.constants import DOCINV_RET_005, DOCINV_RET_006


def _es_linea_retencion(item: DocumentoCtItem) -> bool:
    meta = item.regla_motor or {}
    if (
        isinstance(meta, dict)
        and str(meta.get("capa", "")).lower() == CAPA_MOTOR_RETENCION
    ):
        return True
    obs = (item.observaciones or "").lower()
    return "retención" in obs or "retencion" in obs or "tipo_ret=" in obs


def _es_linea_forma_pago(item: DocumentoCtItem) -> bool:
    meta = item.regla_motor or {}
    if (
        isinstance(meta, dict)
        and str(meta.get("capa", "")).lower() == CAPA_MOTOR_FORMA_PAGO
    ):
        return True
    return "forma de pago" in (item.observaciones or "").lower() or "fp_id=" in (
        item.observaciones or ""
    )


class ReimputacionRetencionService:
    """
    (a) Vuelve a ejecutar el bloque de terceros/retenciones.
    (b) Recalcula forma de pago neta (= bruto − retenciones).
    No toca IVA / proceso / gasto / AF.
    """

    @staticmethod
    @atomic_tenant_from_context
    def reimputar_asiento(documento: Documento) -> dict[str, Any]:
        """
        Borra líneas CT de retención + FP y las regenera con el motor vigente.

        Raises:
            DocumentoInvalidDataError: sin asiento (DOCINV_RET_005), periodo
            cerrado (PER_007) o fallo de reglas (DOCINV_RET_006 / CTBEVT_*).
        """
        documento_ct = (
            DocumentoCt.objects.select_for_update()
            .filter(documento_inv_origen_id=documento.id, anulado=False)
            .order_by("-id")
            .first()
        )
        if documento_ct is None:
            raise DocumentoInvalidDataError(
                mensaje=(
                    "El documento aún no tiene asiento contable automático. "
                    "No hay nada que reimputar."
                ),
                solucion=(
                    "Contabilice primero el documento; luego use "
                    "recalcular_asiento / retencion/recalcular."
                ),
                error_code=DOCINV_RET_005,
                campo="documento_ct",
            )
        # Solo reimputación CT exige periodo abierto (cálculo INV no).
        periodo_existe_y_esta_abierto(documento_ct.anio, documento_ct.mes)

        try:
            ctx = preparar_contexto(documento)
            validar_forma_pago(ctx)
            validar_retenciones(ctx)
            lineas_fp = generar_lineas_forma_pago_desde_contexto(ctx)
            resultado_ret = generar_lineas_retenciones_desde_contexto(ctx)
            if resultado_ret.total_retenciones > 0:
                lineas_fp = ajustar_lineas_forma_pago_por_retenciones(
                    lineas_fp, resultado_ret.total_retenciones
                )
        except ContabilizarDocumentoReglaError as exc:
            raise DocumentoInvalidDataError(
                mensaje=str(exc),
                solucion="Revise parametrización de terceros / forma de pago / ReteICA.",
                error_code=getattr(exc, "code", None) or DOCINV_RET_006,
                campo="retencion",
            ) from exc

        items = list(
            DocumentoCtItem.objects.filter(documento=documento_ct).order_by(
                "numero_item"
            )
        )
        borrados_ret = 0
        borrados_fp = 0
        for item in items:
            if _es_linea_retencion(item):
                item.delete()
                borrados_ret += 1
            elif _es_linea_forma_pago(item):
                item.delete()
                borrados_fp += 1

        max_num = (
            DocumentoCtItem.objects.filter(documento=documento_ct).aggregate(
                m=Max("numero_item")
            )["m"]
            or 0
        )
        creados = 0
        for linea in list(lineas_fp) + list(resultado_ret.lineas):
            max_num += 1
            payload = MotorReglasInventarioV1.linea_a_payload(linea, documento_ct.id)
            DocumentoCtItem.objects.create(
                documento=documento_ct,
                numero_item=max_num,
                cuenta_contable_id=payload["cuenta_contable"],
                tercero_id=payload.get("tercero"),
                centro_costo_id=payload.get("centro_costo"),
                valor_movimiento=Decimal(payload["valor_movimiento"]),
                debito_credito=payload["debito_credito"],
                observaciones=payload.get("observaciones") or "",
                regla_motor=payload.get("regla_motor") or {},
            )
            creados += 1

        recalcular_totales_documento(documento_ct.pk)
        return {
            "documento_ct_id": documento_ct.id,
            "lineas_retencion_eliminadas": borrados_ret,
            "lineas_forma_pago_eliminadas": borrados_fp,
            "lineas_creadas": creados,
            "total_retenciones": str(resultado_ret.total_retenciones),
        }
