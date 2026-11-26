"""Resumen de checkout QR — solo propina visible al comensal."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.pos.utils.propina_precuenta import calcular_propina_precuenta
from ewoa.pos_qr.services.qr_pago_wompi_service import QrPagoWompiService
from ewoa.pos_qr.services.qr_token_resolver import QrSessionContext


class QrPagoCheckoutService:
    @classmethod
    def build_resumen(
        cls,
        ctx: QrSessionContext,
        documento_id: int,
    ) -> dict[str, Any]:
        """
        Totales para pantalla de pago QR.

        Flete y domicilio del tipo de documento no se exponen al comensal;
        tampoco se exigen al pagar (ver DocumentoService._es_pedido_qr).
        """
        documento = QrPagoWompiService._get_documento_para_pago(
            documento_id=documento_id,
            mesa_id=ctx.mesa_id,
            token=ctx.token,
        )
        tipo = documento.tipo_de_documento
        propina_info = calcular_propina_precuenta(documento)
        subtotal = Decimal(str(documento.tot_gran_total or 0))
        cab_req_propina = int(getattr(tipo, "cab_req_propina", 0) or 0)
        propina_sugerida = (
            propina_info["valor"]
            if cab_req_propina != CabReqTipoDocumentoChoices.NO
            else Decimal("0")
        )
        return {
            "documento_id": documento.id,
            "mesa_nombre": ctx.mesa.descripcion,
            "subtotal": float(subtotal),
            "propina_habilitada": cab_req_propina != CabReqTipoDocumentoChoices.NO,
            "propina_opcional": cab_req_propina
            != CabReqTipoDocumentoChoices.SI_REQUERIDO,
            "propina_porcentaje_sugerido": int(propina_info["porcentaje"]),
            "propina_valor_sugerido": float(propina_sugerida),
            "total_sin_propina": float(subtotal),
        }

    @staticmethod
    def normalize_propina(
        propina_raw: Any,
        *,
        cab_req_propina: int,
        documento=None,
    ) -> Decimal:
        """
        Normaliza propina del checkout QR.

        - ``NO`` → siempre 0.
        - ``SI_REQUERIDO`` → fija al valor sugerido del tipo de documento
          (el comensal no puede omitirla ni cambiarla).
        - Opcional → acepta el valor enviado (≥ 0).
        """
        from ewoa.pos_qr.errors.errores_qr_pago import QrPagoValidationError

        if cab_req_propina == CabReqTipoDocumentoChoices.NO:
            return Decimal("0")

        if cab_req_propina == CabReqTipoDocumentoChoices.SI_REQUERIDO:
            if documento is None:
                propina = Decimal(str(propina_raw or 0))
            else:
                propina = Decimal(
                    str(calcular_propina_precuenta(documento).get("valor") or 0)
                )
            if propina <= 0:
                raise QrPagoValidationError(
                    detail={
                        "message": "Propina requerida",
                        "errors": [
                            {
                                "code": "QRPAGO_030",
                                "message": "Debe indicar un valor de propina",
                                "field": "propina",
                            }
                        ],
                    }
                )
            return propina.quantize(Decimal("0.01"))

        propina = Decimal(str(propina_raw or 0))
        if propina < 0:
            propina = Decimal("0")
        return propina.quantize(Decimal("0.01"))
