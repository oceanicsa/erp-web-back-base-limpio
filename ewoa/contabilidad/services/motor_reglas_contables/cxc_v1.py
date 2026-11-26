"""Motor de reglas contables v1 — recibos de caja CxC.

- Débito tesorería: forma de pago (clase Factura venta) en el cobro del recibo.
- Crédito cartera: forma de pago de cada factura pagada (``valor_pagado``).
- Débitos adicionales: descuento (TI), retefuente/reteICA (terceros).
- Ajuste al peso (cabecera): débito si falta tesorería vs aplicado; crédito si sobra.
- Créditos adicionales: anticipo (conceptos de venta).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
    CuentaBancariaCajaCuentaContable,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
    FormaPagoCuentaContable,
    naturaleza_movimiento_por_clase,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.motor_reglas_contables.cxc_recibo_parametros_v1 import (
    acumular_conceptos_detalle_recibo,
    acumular_devoluciones_nc_documento,
    obtener_cuenta_ajuste_al_peso_cxc,
    obtener_cuenta_anticipo_cliente_cxc,
    resolver_cuenta_ingreso_nd,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    LineaAsientoPropuesta,
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega,
    etiqueta_clase_documento,
    etiqueta_cuenta_bancaria_caja,
    etiqueta_documento,
    etiqueta_forma_pago,
    etiqueta_recibo_cxc,
)
from ewoa.cxc.models.recibo import ReciboCaja, TipoDocumentoReciboChoices
from ewoa.cxc.utils.interfaz_contabilidad import documento_es_saldo_inicial_cxc
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


class MotorReglasCxcV1:
    """
    Traduce un ``ReciboCaja`` en líneas de asiento propuestas (v1).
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

    @staticmethod
    def _centro_costo_cuenta_recibo(
        recibo: ReciboCaja,
        cuenta_id: int,
        cuentas_cache: dict[int, PlanDeCuentas | None],
    ) -> int | None:
        cuenta = cuentas_cache.get(cuenta_id)
        if cuenta_id not in cuentas_cache:
            cuenta = PlanDeCuentas.objects.filter(pk=cuenta_id).first()
            cuentas_cache[cuenta_id] = cuenta
        return centro_costo_id_para_cuenta_desde_bodega(
            bodega=recibo.bodega,
            cuenta=cuenta,
            contexto=etiqueta_recibo_cxc(recibo),
        )

    @classmethod
    def _cuenta_tesoreria_linea(cls, mov, recibo: ReciboCaja) -> int:
        """
        Resuelve PUC de tesorería: forma de pago (FV) o banco legado.
        """
        if mov.forma_pago_id and mov.cuenta_bancaria_caja_id:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_046",
                (
                    f"En {etiqueta_recibo_cxc(recibo)} hay una línea de cobro con "
                    "forma de pago y cuenta bancaria a la vez. Indique solo uno."
                ),
            )
        if mov.forma_pago_id:
            fp_cuenta = (
                FormaPagoCuentaContable.objects.filter(
                    forma_pago_id=mov.forma_pago_id,
                    clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
                )
                .select_related("cuenta_contable")
                .first()
            )
            if fp_cuenta is None or fp_cuenta.cuenta_contable_id is None:
                fp = etiqueta_forma_pago(forma_pago_id=mov.forma_pago_id)
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_032",
                    (
                        f"En {etiqueta_recibo_cxc(recibo)}, la forma de pago {fp} "
                        "no tiene cuenta PUC de tesorería para Factura venta. "
                        "Asigne la cuenta en Contabilidad → Parámetros → "
                        "Formas de pago y reintente el evento en cola."
                    ),
                )
            return int(fp_cuenta.cuenta_contable_id)

        if mov.cuenta_bancaria_caja_id:
            param = (
                CuentaBancariaCajaCuentaContable.objects.filter(
                    cuenta_bancaria_caja_id=mov.cuenta_bancaria_caja_id,
                )
                .select_related("cuenta_contable")
                .first()
            )
            if param is None or param.cuenta_contable_id is None:
                caja = etiqueta_cuenta_bancaria_caja(mov.cuenta_bancaria_caja)
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_032",
                    (
                        f"En {etiqueta_recibo_cxc(recibo)}, la tesorería {caja} "
                        "no tiene cuenta contable en el PUC. "
                        "Revise Contabilidad → Parámetros → Cuentas bancarias / caja."
                    ),
                )
            return int(param.cuenta_contable_id)

        raise ContabilizarDocumentoReglaError(
            "CTBEVT_032",
            (
                f"En {etiqueta_recibo_cxc(recibo)} hay una línea de cobro sin "
                "forma de pago ni cuenta bancaria. Indique la forma de pago."
            ),
        )

    @classmethod
    def generar_lineas(
        cls,
        recibo: ReciboCaja,
    ) -> list[LineaAsientoPropuesta]:
        # pylint: disable=too-many-locals,too-many-branches,too-many-statements
        tipo_doc = recibo.tipo_documento_recibo
        if tipo_doc not in (
            TipoDocumentoReciboChoices.RECIBO,
            TipoDocumentoReciboChoices.NOTA_CREDITO,
            TipoDocumentoReciboChoices.NOTA_DEBITO,
        ):
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_031",
                (
                    f"{etiqueta_recibo_cxc(recibo)} es de un tipo no soportado en "
                    "contabilización automática. Use recibo, nota crédito o "
                    "nota débito."
                ),
            )
        es_nota_credito = tipo_doc == TipoDocumentoReciboChoices.NOTA_CREDITO
        es_nota_debito = tipo_doc == TipoDocumentoReciboChoices.NOTA_DEBITO
        es_recibo = tipo_doc == TipoDocumentoReciboChoices.RECIBO
        if es_nota_credito:
            naturaleza_banco = DebitoCreditoChoices.DEBITO
            naturaleza_cartera = DebitoCreditoChoices.CREDITO
            naturaleza_devoluciones = DebitoCreditoChoices.DEBITO
            naturaleza_ingreso_nd = DebitoCreditoChoices.CREDITO
        elif es_nota_debito:
            naturaleza_banco = DebitoCreditoChoices.CREDITO
            naturaleza_cartera = DebitoCreditoChoices.DEBITO
            naturaleza_devoluciones = DebitoCreditoChoices.CREDITO
            naturaleza_ingreso_nd = DebitoCreditoChoices.CREDITO
        else:
            naturaleza_banco = DebitoCreditoChoices.DEBITO
            naturaleza_cartera = DebitoCreditoChoices.CREDITO
            naturaleza_devoluciones = DebitoCreditoChoices.DEBITO
            naturaleza_ingreso_nd = DebitoCreditoChoices.CREDITO
        if (recibo.valor_excedente or 0) > 0 and not recibo.facturas_pagadas.exists():
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_034",
                (
                    f"{etiqueta_recibo_cxc(recibo)} tiene excedente sin facturas "
                    "asociadas. Asocie facturas o contabilice manualmente."
                ),
            )

        tercero_id = recibo.tercero_id
        lineas: list[LineaAsientoPropuesta] = []
        cuentas_puc: dict[int, PlanDeCuentas | None] = {}

        total_banco = Decimal("0")
        for mov in recibo.cuentas_bancarias.select_related(
            "forma_pago",
            "cuenta_bancaria_caja__banco_caja",
        ):
            valor = Decimal(mov.valor_recibido or 0)
            if valor <= 0:
                continue
            cuenta_id = cls._cuenta_tesoreria_linea(mov, recibo)
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=valor,
                    debito_credito=naturaleza_banco,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_id, cuentas_puc
                    ),
                    observaciones="Tesorería recibo CxC",
                )
            )
            total_banco += valor

        anticipo_aplicado = Decimal(recibo.valor_anticipo_aplicado or 0)
        if anticipo_aplicado > 0:
            cuenta_ant = obtener_cuenta_anticipo_cliente_cxc()
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_ant,
                    valor_movimiento=anticipo_aplicado,
                    debito_credito=naturaleza_banco,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_ant, cuentas_puc
                    ),
                    observaciones="Anticipo aplicado recibo CxC",
                )
            )

        descuentos_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        retenciones_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        devoluciones_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        ingreso_nd_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        cartera_por_cuenta: dict[int, Decimal] = defaultdict(Decimal)
        total_omitido_saldo_inicial = Decimal("0")
        facturas = recibo.facturas_pagadas.select_related(
            "documento__tipo_de_documento",
            "documento__forma_de_pago",
            "documento__cxc_documento__forma_de_pago",
        )
        for detalle in facturas:
            valor = Decimal(detalle.valor_pagado or 0)
            if valor <= 0:
                continue
            documento = detalle.documento
            if documento_es_saldo_inicial_cxc(documento):
                total_omitido_saldo_inicial += valor
                continue
            tipo_factura = documento.tipo_de_documento
            if tipo_factura is None:
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_035",
                    (
                        f"En {etiqueta_recibo_cxc(recibo)} una factura pagada "
                        f"({etiqueta_documento(documento)}) no tiene tipo de documento."
                    ),
                )
            clase_documento = int(tipo_factura.clase_documento)
            forma_pago_id = documento.forma_de_pago_id
            if forma_pago_id is None and hasattr(documento, "cxc_documento"):
                cxc_doc = getattr(documento, "cxc_documento", None)
                if cxc_doc is not None:
                    forma_pago_id = cxc_doc.forma_de_pago_id
            if forma_pago_id is None:
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_036",
                    (
                        f"En {etiqueta_recibo_cxc(recibo)} la factura "
                        f"{etiqueta_documento(documento)} no tiene forma de pago "
                        "en cartera. Complete la forma de pago en el documento CxC "
                        "o en Parámetros → Formas de pago para esa clase."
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
                    "CTBEVT_037",
                    (
                        f"En {etiqueta_recibo_cxc(recibo)} la factura "
                        f"{etiqueta_documento(documento)} usa la forma de pago {fp} "
                        f"sin cuenta PUC de cartera para {clase}. "
                        "En Parámetros → Formas de pago (vista Excel), asigne "
                        "esa forma de pago y clase; guarde y reintente el evento."
                    ),
                )
            naturaleza_fp = naturaleza_movimiento_por_clase(clase_documento)
            if not naturaleza_fp:
                clase_txt = etiqueta_clase_documento(clase_documento)
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_038",
                    (
                        f"En {etiqueta_recibo_cxc(recibo)}, la factura "
                        f"{etiqueta_documento(documento)} es {clase_txt} "
                        f"(clase {clase_documento}), no soportada en cartera "
                        "automática (p. ej. saldo inicial CxC). Use facturas "
                        "FEP/FV habituales o contabilice el recibo manualmente."
                    ),
                )
            cartera_por_cuenta[fp_cuenta.cuenta_contable_id] += valor
            if es_nota_credito:
                acumular_devoluciones_nc_documento(
                    documento, valor, devoluciones_por_cuenta
                )
            elif es_nota_debito:
                cuenta_ing = resolver_cuenta_ingreso_nd(documento)
                ingreso_nd_por_cuenta[cuenta_ing] += valor

            desc = Decimal(detalle.valor_descuento or 0)
            rf = Decimal(detalle.valor_retefuente or 0)
            ri = Decimal(detalle.valor_reteica or 0)
            if desc > 0 or rf > 0 or ri > 0:
                acumular_conceptos_detalle_recibo(
                    documento,
                    valor_descuento=desc,
                    valor_retefuente=rf,
                    valor_reteica=ri,
                    descuentos=descuentos_por_cuenta,
                    retenciones=retenciones_por_cuenta,
                )

        if total_omitido_saldo_inicial > 0:
            cls._reducir_tesoreria_por_importe_omitido(
                lineas,
                total_omitido_saldo_inicial,
                "Tesorería recibo CxC",
            )
            total_banco = max(
                Decimal("0"),
                total_banco - total_omitido_saldo_inicial,
            )

        naturaleza_concepto_debito = naturaleza_banco
        naturaleza_concepto_credito = naturaleza_cartera
        if es_nota_credito:
            naturaleza_concepto_debito = naturaleza_devoluciones

        for cuenta_id, monto in devoluciones_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_devoluciones,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_id, cuentas_puc
                    ),
                    observaciones="Devoluciones NC CxC",
                )
            )
        for cuenta_id, monto in ingreso_nd_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_ingreso_nd,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_id, cuentas_puc
                    ),
                    observaciones="Ingreso ND CxC",
                )
            )

        for cuenta_id, monto in descuentos_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_concepto_debito,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_id, cuentas_puc
                    ),
                    observaciones="Descuento recibo CxC",
                )
            )
        for cuenta_id, monto in retenciones_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=monto,
                    debito_credito=naturaleza_concepto_debito,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_id, cuentas_puc
                    ),
                    observaciones="Retención recibo CxC",
                )
            )
        total_aplicado_cartera = sum(cartera_por_cuenta.values(), Decimal("0"))
        total_entrada_tesoreria = total_banco + anticipo_aplicado
        ajuste_cab = Decimal(recibo.ajuste_al_peso or 0)
        if ajuste_cab > 0:
            cuenta_ajuste = obtener_cuenta_ajuste_al_peso_cxc()
            if total_aplicado_cartera > total_entrada_tesoreria:
                naturaleza_ajuste = naturaleza_banco
            else:
                naturaleza_ajuste = naturaleza_concepto_credito
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_ajuste,
                    valor_movimiento=ajuste_cab,
                    debito_credito=naturaleza_ajuste,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_ajuste, cuentas_puc
                    ),
                    observaciones="Ajuste al peso recibo CxC",
                )
            )
        excedente = Decimal(recibo.valor_excedente or 0)
        if excedente > 0:
            cuenta_ant = obtener_cuenta_anticipo_cliente_cxc()
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_ant,
                    valor_movimiento=excedente,
                    debito_credito=naturaleza_concepto_credito,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_ant, cuentas_puc
                    ),
                    observaciones="Anticipo cliente recibo CxC",
                )
            )

        total_cartera = Decimal("0")
        for cuenta_id, valor in cartera_por_cuenta.items():
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta_id,
                    valor_movimiento=valor,
                    debito_credito=naturaleza_cartera,
                    tercero_id=tercero_id,
                    centro_costo_id=cls._centro_costo_cuenta_recibo(
                        recibo, cuenta_id, cuentas_puc
                    ),
                    observaciones="Cartera recibo CxC",
                )
            )
            total_cartera += valor

        total_entrada = total_banco + anticipo_aplicado
        if es_recibo and total_entrada <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_039",
                (
                    f"{etiqueta_recibo_cxc(recibo)} no tiene valor en tesorería ni "
                    "anticipo aplicado. Indique el importe recibido."
                ),
            )
        if es_nota_credito and total_entrada <= 0 and not devoluciones_por_cuenta:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_045",
                (
                    f"{etiqueta_recibo_cxc(recibo)} es nota crédito sin contrapartida "
                    "(devoluciones o tesorería). Asocie facturas o registre banco."
                ),
            )
        if es_nota_debito and total_entrada <= 0 and not ingreso_nd_por_cuenta:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_045",
                (
                    f"{etiqueta_recibo_cxc(recibo)} es nota débito sin contrapartida "
                    "(ingreso o tesorería). Asocie facturas."
                ),
            )
        if total_cartera <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_040",
                (
                    f"{etiqueta_recibo_cxc(recibo)} no tiene valor aplicado a "
                    "facturas. Asocie al menos una factura con importe pagado."
                ),
            )
        MotorReglasInventarioV1._validar_cuadrado(  # pylint: disable=protected-access
            lineas
        )
        return lineas

    @staticmethod
    def linea_a_payload(linea: LineaAsientoPropuesta, documento_ct_id: int):
        return MotorReglasInventarioV1.linea_a_payload(linea, documento_ct_id)
