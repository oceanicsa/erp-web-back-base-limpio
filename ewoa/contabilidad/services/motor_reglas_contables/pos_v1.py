"""
Motor de reglas contables v1 — recibos ingreso/egreso POS.

- Ingreso: débito caja (``FormaPagoCuentaContable`` FV) / crédito contrapartida POS.
- Egreso: crédito caja / débito contrapartida POS.
"""

from __future__ import annotations

from decimal import Decimal

from ewoa.contabilidad.constants.eventos_contabilidad import (
    TIPO_RECIBO_POS_EGRESO,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.models.pos_recibo_cuenta_contable import (
    PosReciboCuentaContable,
    TipoReciboPosCuentaContableChoices,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    LineaAsientoPropuesta,
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_forma_pago,
    etiqueta_pos_recibo,
    observaciones_pos_tesoreria,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso


class MotorReglasPosV1:
    """Traduce un recibo POS en líneas de asiento propuestas (v1)."""

    @classmethod
    def generar_lineas_ingreso(
        cls, recibo: PosReciboIngreso
    ) -> list[LineaAsientoPropuesta]:
        return cls._generar_lineas(
            recibo,
            tipo_recibo=TipoReciboPosCuentaContableChoices.INGRESO,
            nat_caja=DebitoCreditoChoices.DEBITO,
            nat_contra=DebitoCreditoChoices.CREDITO,
            capa="ingreso",
        )

    @classmethod
    def generar_lineas_egreso(
        cls, recibo: PosReciboEgreso
    ) -> list[LineaAsientoPropuesta]:
        return cls._generar_lineas(
            recibo,
            tipo_recibo=TipoReciboPosCuentaContableChoices.EGRESO,
            nat_caja=DebitoCreditoChoices.CREDITO,
            nat_contra=DebitoCreditoChoices.DEBITO,
            capa="egreso",
        )

    @classmethod
    def generar_lineas_por_tipo(
        cls,
        recibo,
        tipo_recibo_pos: str,
    ) -> list[LineaAsientoPropuesta]:
        if tipo_recibo_pos == TIPO_RECIBO_POS_INGRESO:
            if not isinstance(recibo, PosReciboIngreso):
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_066",
                    "El recibo no es de ingreso POS.",
                )
            return cls.generar_lineas_ingreso(recibo)
        if tipo_recibo_pos == TIPO_RECIBO_POS_EGRESO:
            if not isinstance(recibo, PosReciboEgreso):
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_066",
                    "El recibo no es de egreso POS.",
                )
            return cls.generar_lineas_egreso(recibo)
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_066",
            (
                f"El tipo de recibo POS «{tipo_recibo_pos}» no está soportado "
                "en contabilización automática."
            ),
        )

    @classmethod
    def _generar_lineas(
        cls,
        recibo,
        *,
        tipo_recibo: int,
        nat_caja: str,
        nat_contra: str,
        capa: str,
    ) -> list[LineaAsientoPropuesta]:
        if recibo.anulado:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_065",
                (
                    f"{etiqueta_pos_recibo(recibo)} está anulado y no puede contabilizarse. "
                    "Reactive el recibo o omita la contabilización automática."
                ),
            )
        valor = normalizar_monto_contable(recibo.valor or 0)
        if valor <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_064",
                (
                    f"{etiqueta_pos_recibo(recibo)} no tiene valor contable. "
                    "Indique un importe mayor a cero."
                ),
            )
        if recibo.forma_de_pago_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_061",
                (
                    f"{etiqueta_pos_recibo(recibo)} no tiene forma de pago. "
                    "Seleccione la forma de pago del recibo."
                ),
            )

        param_fp = (
            FormaPagoCuentaContable.objects.filter(
                forma_pago_id=recibo.forma_de_pago_id,
                clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            )
            .select_related("cuenta_contable")
            .first()
        )
        if param_fp is None or param_fp.cuenta_contable_id is None:
            fp = etiqueta_forma_pago(
                forma_pago=getattr(recibo, "forma_de_pago", None),
                forma_pago_id=recibo.forma_de_pago_id,
            )
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_062",
                (
                    f"En {etiqueta_pos_recibo(recibo)} la forma de pago {fp} "
                    "no tiene cuenta de caja configurada para facturas de venta. "
                    "Revise Contabilidad → Formas de pago / PUC."
                ),
            )

        param_contra = (
            PosReciboCuentaContable.objects.filter(tipo_recibo=tipo_recibo)
            .select_related("cuenta_contable")
            .first()
        )
        if param_contra is None or param_contra.cuenta_contable_id is None:
            tipo_label = "ingreso" if capa == "ingreso" else "egreso"
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_063",
                (
                    f"No hay cuenta contrapartida configurada para recibos POS de {tipo_label}. "
                    "Revise Contabilidad → Recibos POS / PUC."
                ),
            )

        tercero_id = recibo.tercero_id
        cuenta_caja = param_fp.cuenta_contable
        cuenta_contra = param_contra.cuenta_contable
        lineas = [
            LineaAsientoPropuesta(
                cuenta_contable_id=param_fp.cuenta_contable_id,
                valor_movimiento=valor,
                debito_credito=nat_caja,
                tercero_id=tercero_id,
                centro_costo_id=cls._centro_costo_id(recibo, cuenta_caja),
                observaciones=observaciones_pos_tesoreria(
                    es_caja=True,
                    cuenta=cuenta_caja,
                ),
            ),
            LineaAsientoPropuesta(
                cuenta_contable_id=param_contra.cuenta_contable_id,
                valor_movimiento=valor,
                debito_credito=nat_contra,
                tercero_id=tercero_id,
                centro_costo_id=cls._centro_costo_id(recibo, cuenta_contra),
                observaciones=observaciones_pos_tesoreria(
                    es_caja=False,
                    cuenta=cuenta_contra,
                ),
            ),
        ]
        MotorReglasInventarioV1._validar_cuadrado(lineas)
        return lineas

    @staticmethod
    def _centro_costo_id(recibo, cuenta) -> int | None:
        if cuenta is None or not cuenta.requiere_centro_costo:
            return None
        tercero = getattr(recibo, "tercero", None)
        centro_costo_id = getattr(tercero, "centro_costo_id", None)
        if centro_costo_id is None:
            tercero = getattr(recibo, "tercero", None)
            tercero_nombre = (
                getattr(tercero, "descripcion", None) or "el tercero del recibo"
            )
            cuenta_codigo = getattr(cuenta, "cuenta_contable", None) or cuenta.pk
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_069",
                (
                    f"En {etiqueta_pos_recibo(recibo)} {tercero_nombre} no tiene centro de costo "
                    f"y la cuenta {cuenta_codigo} lo exige. "
                    "Asigne centro de costo al tercero o cambie la parametrización."
                ),
            )
        return centro_costo_id

    @staticmethod
    def linea_a_payload(linea: LineaAsientoPropuesta, documento_ct_id: int):
        return MotorReglasInventarioV1.linea_a_payload(linea, documento_ct_id)
