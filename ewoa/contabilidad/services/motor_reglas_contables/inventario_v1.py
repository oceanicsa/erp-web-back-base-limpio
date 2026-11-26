"""Motor de reglas contables v1 — documentos de inventario.

Flujo en dos fases (``contexto_motor_inventario``):

1. **Validar** — forma de pago + (
   productos: terceros/TI | gastos: cuentas gasto/IVA/INC).
2. **Generar** — líneas de asiento solo si toda la validación pasó.

Modo ``GASTO`` (HU-04): débitos por gasto/IVA/INC y crédito por cuenta gasto (crédito).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.motor_reglas_contables import (
    contexto_motor_inventario as ctx_motor_inv,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
    formato_importe,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.inventory.models.documentos import Documento


class MotorReglasInventarioV1:
    """
    Traduce un ``Documento`` de inventario en líneas de asiento propuestas.
    """

    @classmethod
    def generar_lineas(cls, documento: Documento) -> list[LineaAsientoPropuesta]:
        ctx = ctx_motor_inv.preparar_contexto(documento)
        ctx_motor_inv.validar_motor_inventario(ctx)
        lineas = ctx_motor_inv.generar_lineas_desde_contexto(ctx)
        cls._validar_cuadrado(lineas, documento)
        return lineas

    @classmethod
    def validar_reglas(cls, documento: Documento) -> None:
        """
        Solo fase de validación (sin generar líneas ni persistir).
        """
        ctx = ctx_motor_inv.preparar_contexto(documento)
        ctx_motor_inv.validar_motor_inventario(ctx)

    @staticmethod
    def _validar_cuadrado(
        lineas: list[LineaAsientoPropuesta],
        documento: Documento | None = None,
    ) -> None:
        debitos = Decimal("0")
        creditos = Decimal("0")
        for linea in lineas:
            if linea.debito_credito == DebitoCreditoChoices.DEBITO:
                debitos += linea.valor_movimiento
            else:
                creditos += linea.valor_movimiento
        if abs(debitos - creditos) > Decimal("0.01"):
            doc = (
                etiqueta_documento(documento)
                if documento is not None
                else "el documento"
            )
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_010",
                (
                    f"En {doc} el asiento propuesto no cuadra: débitos "
                    f"{formato_importe(debitos)} y créditos "
                    f"{formato_importe(creditos)}. "
                    "Revise la parametrización contable "
                    "o los totales del documento."
                ),
            )

    @staticmethod
    def linea_a_payload(
        linea: LineaAsientoPropuesta, documento_ct_id: int
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "documento": documento_ct_id,
            "cuenta_contable": linea.cuenta_contable_id,
            "valor_movimiento": str(normalizar_monto_contable(linea.valor_movimiento)),
            "debito_credito": linea.debito_credito,
            "observaciones": "",
            "regla_motor": linea.regla_motor or {},
            "tarifa_origen": str(linea.tarifa_origen or 0),
            "valor_tarifa_origen": str(linea.valor_tarifa_origen or 0),
            "base_tarifa_origen": str(linea.base_tarifa_origen or 0),
        }
        if linea.tercero_id is not None:
            payload["tercero"] = linea.tercero_id
        if linea.centro_costo_id is not None:
            payload["centro_costo"] = linea.centro_costo_id
        return payload
