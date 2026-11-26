"""Motor de reglas contables v1 — comprobantes de egreso CxP.

- Crédito tesorería: forma de pago FC o cuenta bancaria/caja parametrizada.
- Débito obligación: forma de pago de cada factura compra pagada.
- Créditos adicionales: descuento (TI), retefuente/reteICA (terceros), ajuste en línea.
- Débitos adicionales: ajuste al peso y anticipo (conceptos CxP).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
    FormaPagoCuentaContable,
    naturaleza_movimiento_por_clase,
)
from ewoa.contabilidad.services.motor_reglas_contables.cxp_egreso_parametros_v1 import (
    acumular_conceptos_detalle_egreso,
    acumular_devoluciones_nc_documento,
    obtener_cuenta_ajuste_al_peso_cxp,
    obtener_cuenta_anticipo_proveedor_cxp,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    LineaAsientoPropuesta,
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_clase_documento,
    etiqueta_cuenta_bancaria_caja,
    etiqueta_documento,
    etiqueta_egreso_cxp,
    etiqueta_forma_pago,
)
from ewoa.cxp.models.egreso_pago import EgresoPago, TipoDocumentoEgresoChoices
from ewoa.cxp.utils.interfaz_contabilidad import documento_es_saldo_inicial_cxp
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


class MotorReglasCxpV1:
    """
    Traduce un ``EgresoPago`` en líneas de asiento propuestas (v1).
    """

    @staticmethod
    def _reducir_tesoreria_por_importe_omitido(
        lineas: list[LineaAsientoPropuesta],
        monto_omitido: Decimal,
        observacion_tesoreria: str,
    ) -> None:
        if monto_omitido <= 0:
            return
        restante = monto_omitido
        for idx, linea in enumerate(lineas):
            if linea.observaciones != observacion_tesoreria:
                continue
            if linea.valor_movimiento <= restante:
                restante -= linea.valor_movimiento
                lineas[idx] = replace(linea, valor_movimiento=Decimal("0"))
            else:
                lineas[idx] = replace(
                    linea,
                    valor_movimiento=linea.valor_movimiento - restante,
                )
                restante = Decimal("0")
            if restante <= 0:
                break

    @classmethod
    def _cuenta_tesoreria_linea(cls, mov, egreso: EgresoPago) -> int:
        if mov.forma_pago_id and mov.cuenta_bancaria_caja_id:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_047",
                (
                    f"En {etiqueta_egreso_cxp(egreso)} hay una línea de pago con "
                    "forma de pago y cuenta bancaria a la vez. Indique solo uno."
                ),
            )
        if mov.forma_pago_id:
            fp_cuenta = (
                FormaPagoCuentaContable.objects.filter(
                    forma_pago_id=mov.forma_pago_id,
                    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
                )
                .select_related("cuenta_contable")
                .first()
            )
            if fp_cuenta is None or fp_cuenta.cuenta_contable_id is None:
                fp = etiqueta_forma_pago(forma_pago_id=mov.forma_pago_id)
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_054",
                    (
                        f"En {etiqueta_egreso_cxp(egreso)}, la forma de pago {fp} "
                        "no tiene cuenta PUC de tesorería para Factura compra. "
                        "Asigne la cuenta en Parámetros → Formas de pago y "
                        "reintente el evento en cola."
                    ),
                )
            return int(fp_cuenta.cuenta_contable_id)

        if mov.cuenta_bancaria_caja_id:
            caja = etiqueta_cuenta_bancaria_caja(mov.cuenta_bancaria_caja)
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_054",
                (
                    f"En {etiqueta_egreso_cxp(egreso)}, el pago usa cuenta "
                    f"bancaria/caja ({caja}) sin forma de pago. Edite o recree "
                    "el egreso con forma de pago (PUC en Parámetros → Formas de "
                    "pago, Factura compra) y reintente el evento en cola."
                ),
            )

        raise ContabilizarDocumentoReglaError(
            "CTBEVT_054",
            (
                f"En {etiqueta_egreso_cxp(egreso)} hay una línea de pago sin "
                "forma de pago ni cuenta bancaria. Indique la forma de pago."
            ),
        )

    @classmethod
    def generar_lineas(cls, egreso: EgresoPago) -> list[LineaAsientoPropuesta]:
        # pylint: disable=too-many-locals,too-many-branches,too-many-statements
        tipo_doc = egreso.tipo_documento_egreso
        if tipo_doc not in (
            TipoDocumentoEgresoChoices.PAGO_EGRESO,
            TipoDocumentoEgresoChoices.NOTA_CREDITO,
        ):
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_051",
                (
                    f"{etiqueta_egreso_cxp(egreso)} es de un tipo no soportado en "
                    "contabilización automática v1. Use egreso o nota crédito CxP."
                ),
            )
        es_nota_credito = tipo_doc == TipoDocumentoEgresoChoices.NOTA_CREDITO
        es_pago = tipo_doc == TipoDocumentoEgresoChoices.PAGO_EGRESO
        if es_nota_credito:
            naturaleza_banco = DebitoCreditoChoices.DEBITO
            naturaleza_obligacion = DebitoCreditoChoices.CREDITO
            naturaleza_devoluciones = DebitoCreditoChoices.CREDITO
        else:
            naturaleza_banco = DebitoCreditoChoices.CREDITO
            naturaleza_obligacion = DebitoCreditoChoices.DEBITO
            naturaleza_devoluciones = DebitoCreditoChoices.DEBITO

        if (
            egreso.valor_excedente or 0
        ) > 0 and not egreso.obligaciones_pagadas.exists():
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_053",
                (
                    f"{etiqueta_egreso_cxp(egreso)} tiene excedente sin obligaciones "
                    "asociadas. Asocie obligaciones o contabilice manualmente."
                ),
            )

        tercero_id = egreso.tercero_id
        lineas: list[LineaAsientoPropuesta] = []

        total_tesoreria = Decimal("0")
        for mov in egreso.cuentas_bancarias.select_related(
            "forma_pago",
            "cuenta_bancaria_caja__banco_caja",
        ):
            valor = Decimal(mov.valor_pagado or 0)
            if valor <= 0:
                continue
            cuenta_id = cls._cuenta_tesoreria_linea(mov, egreso)
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=valor,
                    debito_credito=naturaleza_banco,
                    tercero_id=tercero_id,
                    observaciones="Tesorería egreso CxP",
                )
            )
            total_tesoreria += valor

        anticipo_aplicado = Decimal(egreso.valor_anticipo_aplicado or 0)
        if anticipo_aplicado > 0:
            cuenta_ant = obtener_cuenta_anticipo_proveedor_cxp()
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_ant,
                    valor_movimiento=anticipo_aplicado,
                    debito_credito=naturaleza_banco,
                    tercero_id=tercero_id,
                    observaciones="Anticipo aplicado egreso CxP",
                )
            )

        descuentos_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        retenciones_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        ajuste_linea_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        devoluciones_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        obligacion_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        total_omitido_saldo_inicial = Decimal("0")

        obligaciones = egreso.obligaciones_pagadas.select_related(
            "documento__tipo_de_documento",
            "documento__forma_de_pago",
            "documento__cxp_documento__forma_de_pago",
        )
        for detalle in obligaciones:
            valor = Decimal(detalle.valor_pagado or 0)
            if valor <= 0:
                continue
            documento = detalle.documento
            if documento_es_saldo_inicial_cxp(documento):
                total_omitido_saldo_inicial += valor
                continue
            tipo_factura = documento.tipo_de_documento
            if tipo_factura is None:
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_055",
                    (
                        f"En {etiqueta_egreso_cxp(egreso)} una obligación pagada "
                        f"({etiqueta_documento(documento)}) no tiene tipo de documento."
                    ),
                )
            clase_documento = int(tipo_factura.clase_documento)
            forma_pago_id = documento.forma_de_pago_id
            if forma_pago_id is None and hasattr(documento, "cxp_documento"):
                cxp_doc = getattr(documento, "cxp_documento", None)
                if cxp_doc is not None:
                    forma_pago_id = cxp_doc.forma_de_pago_id
            if forma_pago_id is None:
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_056",
                    (
                        f"En {etiqueta_egreso_cxp(egreso)} la obligación "
                        f"{etiqueta_documento(documento)} no tiene forma de pago "
                        "para determinar la cuenta por pagar."
                    ),
                )

            fp_cuenta = (
                FormaPagoCuentaContable.objects.filter(
                    forma_pago_id=forma_pago_id,
                    clase_documento=clase_documento,
                )
                .select_related("cuenta_contable")
                .first()
            )
            if fp_cuenta is None or fp_cuenta.cuenta_contable_id is None:
                fp = etiqueta_forma_pago(forma_pago_id=forma_pago_id)
                clase = etiqueta_clase_documento(clase_documento)
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_057",
                    (
                        f"En {etiqueta_egreso_cxp(egreso)} la obligación "
                        f"{etiqueta_documento(documento)} usa la forma de pago {fp} "
                        f"sin cuenta PUC de obligación para {clase}. "
                        "En Parámetros → Formas de pago (Excel), complete esa "
                        "combinación; guarde y reintente el evento."
                    ),
                )
            naturaleza_fp = naturaleza_movimiento_por_clase(clase_documento)
            if not naturaleza_fp:
                clase_txt = etiqueta_clase_documento(clase_documento)
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_058",
                    (
                        f"En {etiqueta_egreso_cxp(egreso)}, la obligación "
                        f"{etiqueta_documento(documento)} es {clase_txt} "
                        f"(clase {clase_documento}), no soportada en CxP "
                        "automática (p. ej. saldo inicial). Use obligaciones "
                        "FCP habituales o contabilice manualmente."
                    ),
                )
            obligacion_por_cuenta[fp_cuenta.cuenta_contable_id] += valor
            if es_nota_credito:
                acumular_devoluciones_nc_documento(
                    documento, valor, devoluciones_por_cuenta
                )

            desc = Decimal(detalle.valor_descuento or 0)
            rf = Decimal(detalle.valor_retefuente or 0)
            ri = Decimal(detalle.valor_reteica or 0)
            ajuste_linea = Decimal(detalle.ajuste_al_peso or 0)
            if desc > 0 or rf > 0 or ri > 0:
                acumular_conceptos_detalle_egreso(
                    documento,
                    valor_descuento=desc,
                    valor_retefuente=rf,
                    valor_reteica=ri,
                    descuentos=descuentos_por_cuenta,
                    retenciones=retenciones_por_cuenta,
                )
            if ajuste_linea > 0:
                cuenta_ajuste = obtener_cuenta_ajuste_al_peso_cxp()
                ajuste_linea_por_cuenta[cuenta_ajuste] += ajuste_linea

        if total_omitido_saldo_inicial > 0:
            cls._reducir_tesoreria_por_importe_omitido(
                lineas,
                total_omitido_saldo_inicial,
                "Tesorería egreso CxP",
            )
            total_tesoreria = max(
                Decimal("0"),
                total_tesoreria - total_omitido_saldo_inicial,
            )

        if es_nota_credito:
            naturaleza_concepto_credito = naturaleza_devoluciones
        else:
            naturaleza_concepto_credito = naturaleza_banco
        naturaleza_concepto_debito = naturaleza_obligacion

        for cuenta_id, monto in devoluciones_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_devoluciones,
                    tercero_id=tercero_id,
                    observaciones="Devoluciones NC CxP",
                )
            )

        for cuenta_id, monto in descuentos_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_concepto_credito,
                    tercero_id=tercero_id,
                    observaciones="Descuento egreso CxP",
                )
            )
        for cuenta_id, monto in retenciones_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_concepto_credito,
                    tercero_id=tercero_id,
                    observaciones="Retención egreso CxP",
                )
            )
        for cuenta_id, monto in ajuste_linea_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_concepto_credito,
                    tercero_id=tercero_id,
                    observaciones="Ajuste al peso (línea) egreso CxP",
                )
            )

        excedente = Decimal(egreso.valor_excedente or 0)
        if excedente > 0:
            if egreso.excedente_es_anticipo:
                cuenta_exc = obtener_cuenta_anticipo_proveedor_cxp()
                obs_exc = "Anticipo proveedor egreso CxP"
            else:
                cuenta_exc = obtener_cuenta_ajuste_al_peso_cxp()
                obs_exc = "Ajuste al peso excedente egreso CxP"
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_exc,
                    valor_movimiento=excedente,
                    debito_credito=naturaleza_concepto_debito,
                    tercero_id=tercero_id,
                    observaciones=obs_exc,
                )
            )

        total_obligacion = Decimal("0")
        for cuenta_id, valor in obligacion_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=valor,
                    debito_credito=naturaleza_obligacion,
                    tercero_id=tercero_id,
                    observaciones="Obligación egreso CxP",
                )
            )
            total_obligacion += valor

        total_salida = total_tesoreria + anticipo_aplicado
        if es_pago and total_salida <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_059",
                (
                    f"{etiqueta_egreso_cxp(egreso)} no tiene valor en tesorería ni "
                    "anticipo aplicado. Indique el importe pagado."
                ),
            )
        if es_nota_credito and total_salida <= 0 and not devoluciones_por_cuenta:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_045",
                (
                    f"{etiqueta_egreso_cxp(egreso)} es nota crédito sin contrapartida "
                    "(devoluciones o tesorería). Asocie obligaciones o registre banco."
                ),
            )
        if total_obligacion <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_060",
                (
                    f"{etiqueta_egreso_cxp(egreso)} no tiene valor aplicado a "
                    "obligaciones. Asocie al menos una obligación con importe pagado."
                ),
            )
        MotorReglasInventarioV1._validar_cuadrado(  # pylint: disable=protected-access
            lineas
        )
        return lineas

    @staticmethod
    def linea_a_payload(linea: LineaAsientoPropuesta, documento_ct_id: int):
        return MotorReglasInventarioV1.linea_a_payload(linea, documento_ct_id)
