"""
Motor de reglas v1 — forma de pago en documentos de inventario (FV / FC).

Origen del dato:
- ``cab_req_forma_pago = SI_MULTIPLE`` → ``inm_documento_pago`` (una o más líneas).
- ``cab_req_forma_pago = SI_UNICO`` → cabecera si no hay pagos; si hay pagos registrados, usa el detalle de pago.
- Otros casos → cabecera si existe; si no, primer pago registrado (compatibilidad).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
    FormaPagoCuentaContable,
    clase_documento_cuenta_forma_pago,
    naturaleza_movimiento_por_clase,
)
from ewoa.contabilidad.services.motor_reglas_contables.lookup_clase_heredada import (
    first_por_clase_heredada,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega_usuario,
    etiqueta_clase_documento,
    etiqueta_documento,
    etiqueta_forma_pago,
    formato_importe,
    observaciones_forma_pago,
    regla_motor_forma_pago,
)
from ewoa.contabilidad.services.motor_reglas_contables.movimiento_inventario_contable import (
    documento_movimiento_solo_inventario,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices


def _valor_pago_mas_propina(pago) -> Decimal:
    return normalizar_monto_contable(pago.valor_pago or 0) + normalizar_monto_contable(
        getattr(pago, "valor_propina", 0) or 0
    )


def total_propina_documento(documento: Documento) -> Decimal:
    pagos = list(documento.documentos_pagos.all())
    if not pagos:
        return Decimal("0")
    return sum(
        normalizar_monto_contable(getattr(pago, "valor_propina", 0) or 0)
        for pago in pagos
    )


def ajustar_aplicaciones_forma_pago_con_propina(
    aplicaciones: list[AplicacionFormaPago],
    documento: Documento,
) -> list[AplicacionFormaPago]:
    """Incluye propina en el valor contable de forma de pago (contrapartida de propina).

    ``valor_pago`` del documento no incluye propina; la caja sí recibe ambos importes.
    """
    if not aplicaciones:
        return aplicaciones

    pagos_por_id = {pago.pk: pago for pago in documento.documentos_pagos.all()}
    ajustadas: list[AplicacionFormaPago] = []
    propina_asignada = Decimal("0")

    for aplicacion in aplicaciones:
        if (
            aplicacion.documento_pago_id
            and aplicacion.documento_pago_id in pagos_por_id
        ):
            pago = pagos_por_id[aplicacion.documento_pago_id]
            valor = _valor_pago_mas_propina(pago)
            propina_asignada += normalizar_monto_contable(
                getattr(pago, "valor_propina", 0) or 0
            )
        else:
            valor = aplicacion.valor
        ajustadas.append(
            AplicacionFormaPago(
                forma_pago_id=aplicacion.forma_pago_id,
                valor=valor,
                documento_pago_id=aplicacion.documento_pago_id,
            )
        )

    propina_total = total_propina_documento(documento)
    propina_pendiente = propina_total - propina_asignada
    if propina_pendiente > Decimal("0.01") and ajustadas:
        primera = ajustadas[0]
        ajustadas[0] = AplicacionFormaPago(
            forma_pago_id=primera.forma_pago_id,
            valor=primera.valor + propina_pendiente,
            documento_pago_id=primera.documento_pago_id,
        )

    return ajustadas


@dataclass(frozen=True)
class LineaAsientoPropuesta:
    cuenta_contable_id: int
    valor_movimiento: Decimal
    debito_credito: str
    tercero_id: int | None = None
    centro_costo_id: int | None = None
    observaciones: str = ""
    documento_pago_id: int | None = None
    documento_item_id: int | None = None
    # Metadatos del motor (capa FP / retención / TI / gasto…). No van en observaciones.
    regla_motor: dict | None = None
    # ReteFuente / ReteICA: tarifa y base del cálculo (certificados de retención).
    tarifa_origen: Decimal = Decimal("0")
    valor_tarifa_origen: Decimal = Decimal("0")
    base_tarifa_origen: Decimal = Decimal("0")


@dataclass(frozen=True)
class AplicacionFormaPago:
    """
    Una forma de pago con su valor a contabilizar.
    """

    forma_pago_id: int
    valor: Decimal
    documento_pago_id: int | None = None


def resolver_aplicaciones_forma_pago(documento: Documento) -> list[AplicacionFormaPago]:
    """
    Determina las formas de pago y valores según ``cab_req_forma_pago`` del tipo doc.
    """
    if documento_movimiento_solo_inventario(documento):
        return []
    tipo = documento.tipo_de_documento
    cab_req = int(tipo.cab_req_forma_pago)
    total_documento = Decimal(documento.tot_gran_total or 0)

    if cab_req == CabReqFormaPagoChoices.SI_MULTIPLE:
        pagos = list(
            documento.documentos_pagos.select_related("forma_pago").order_by("id")
        )
        if not pagos:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_001",
                (
                    f"{etiqueta_documento(documento)} requiere formas de pago en el detalle "
                    "pero no tiene ninguna registrada. Agregue al menos una línea de pago."
                ),
            )
        aplicaciones: list[AplicacionFormaPago] = []
        total_pagos = Decimal("0")
        for pago in pagos:
            valor = normalizar_monto_contable(pago.valor_pago or 0)
            if valor <= 0:
                fp = etiqueta_forma_pago(forma_pago=pago.forma_pago)
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_012",
                    (
                        f"En {etiqueta_documento(documento)} la forma de pago {fp} "
                        "tiene valor cero o vacío. Indique el importe pagado."
                    ),
                )
            aplicaciones.append(
                AplicacionFormaPago(
                    forma_pago_id=int(pago.forma_pago_id),
                    valor=valor,
                    documento_pago_id=pago.pk,
                )
            )
            total_pagos += valor
        if total_documento > 0 and abs(total_pagos - total_documento) > Decimal("0.01"):
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_011",
                (
                    f"En {etiqueta_documento(documento)} la suma de formas de pago "
                    f"({formato_importe(total_pagos)}) no coincide con el total del documento "
                    f"({formato_importe(total_documento)}). "
                    "Revise los importes de cada línea de pago."
                ),
            )
        return aplicaciones

    if cab_req == CabReqFormaPagoChoices.SI_UNICO:
        pagos = list(
            documento.documentos_pagos.select_related("forma_pago").order_by("id")
        )
        if pagos:
            aplicaciones: list[AplicacionFormaPago] = []
            total_pagos = Decimal("0")
            for pago in pagos:
                valor = normalizar_monto_contable(pago.valor_pago or 0)
                if valor <= 0:
                    fp = etiqueta_forma_pago(forma_pago=pago.forma_pago)
                    raise ContabilizarDocumentoReglaError(
                        "CTBEVT_012",
                        (
                            f"En {etiqueta_documento(documento)} la forma de pago {fp} "
                            "tiene valor cero o vacío. Indique el importe pagado."
                        ),
                    )
                aplicaciones.append(
                    AplicacionFormaPago(
                        forma_pago_id=int(pago.forma_pago_id),
                        valor=valor,
                        documento_pago_id=pago.pk,
                    )
                )
                total_pagos += valor
            if total_documento > 0 and abs(total_pagos - total_documento) > Decimal(
                "0.01"
            ):
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_011",
                    (
                        f"En {etiqueta_documento(documento)} la suma de formas de pago "
                        f"({formato_importe(total_pagos)}) no coincide con el total del documento "
                        f"({formato_importe(total_documento)}). "
                        "Revise los importes de cada línea de pago."
                    ),
                )
            return aplicaciones
        if documento.forma_de_pago_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_001",
                (
                    f"{etiqueta_documento(documento)} no tiene forma de pago en la cabecera. "
                    "Seleccione la forma de pago antes de contabilizar."
                ),
            )
        if total_documento <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_004",
                "El documento no tiene valor total para contabilizar.",
            )
        return [
            AplicacionFormaPago(
                forma_pago_id=int(documento.forma_de_pago_id),
                valor=normalizar_monto_contable(total_documento),
                documento_pago_id=None,
            )
        ]

    # NO u otros: cabecera o primer pago (retrocompatibilidad).
    if documento.forma_de_pago_id:
        if total_documento <= 0:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_004",
                "El documento no tiene valor total para contabilizar.",
            )
        return [
            AplicacionFormaPago(
                forma_pago_id=int(documento.forma_de_pago_id),
                valor=normalizar_monto_contable(total_documento),
                documento_pago_id=None,
            )
        ]

    pago = (
        documento.documentos_pagos.select_related("forma_pago").order_by("id").first()
    )
    if pago is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_001",
            (
                f"{etiqueta_documento(documento)} no tiene forma de pago. "
                "Indíquela en la cabecera o en el detalle de pagos."
            ),
        )
    valor = normalizar_monto_contable(pago.valor_pago or total_documento or 0)
    if valor <= 0:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_004",
            "El documento no tiene valor total para contabilizar.",
        )
    return [
        AplicacionFormaPago(
            forma_pago_id=int(pago.forma_pago_id),
            valor=valor,
            documento_pago_id=pago.pk,
        )
    ]


def _tercero_para_cuenta(documento: Documento, cuenta) -> int | None:
    if cuenta is not None and getattr(cuenta, "requiere_nit", False):
        from ewoa.cxc.utils.tercero_documento_cxc import tercero_id_cxc_desde_documento

        return tercero_id_cxc_desde_documento(documento) or documento.tercero_id
    return documento.tercero_id


def _observaciones_forma_pago(aplicacion: AplicacionFormaPago) -> str:
    return observaciones_forma_pago(
        forma_pago=None,
        documento_pago_id=aplicacion.documento_pago_id,
        forma_pago_id=aplicacion.forma_pago_id,
    )


def _regla_motor_forma_pago(aplicacion: AplicacionFormaPago) -> dict:
    return regla_motor_forma_pago(
        forma_pago=None,
        documento_pago_id=aplicacion.documento_pago_id,
        forma_pago_id=aplicacion.forma_pago_id,
    )


def generar_lineas_forma_pago(documento: Documento) -> list[LineaAsientoPropuesta]:
    """Genera líneas de forma de pago (uso directo en tests del módulo FP).

    El motor completo usa ``generar_lineas_forma_pago_desde_contexto``.
    """
    tipo = documento.tipo_de_documento
    clase_documento = int(tipo.clase_documento)
    clase_cuenta = clase_documento_cuenta_forma_pago(clase_documento)
    naturaleza_fp = naturaleza_movimiento_por_clase(clase_documento)
    if not naturaleza_fp:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_003",
            "La clase de documento no tiene naturaleza contable definida.",
        )

    aplicaciones = resolver_aplicaciones_forma_pago(documento)
    lineas: list[LineaAsientoPropuesta] = []

    for aplicacion in aplicaciones:
        fp_cuenta = first_por_clase_heredada(
            FormaPagoCuentaContable.objects.select_related("cuenta_contable"),
            clase_documento=clase_documento,
            forma_pago_id=aplicacion.forma_pago_id,
        )
        if fp_cuenta is None or fp_cuenta.cuenta_contable_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_002",
                _mensaje_sin_cuenta_forma_pago(
                    documento,
                    aplicacion.forma_pago_id,
                    clase_cuenta,
                ),
            )
        cuenta = fp_cuenta.cuenta_contable
        contexto_fp = (
            f"En {etiqueta_documento(documento)} la forma de pago "
            f"{etiqueta_forma_pago(forma_pago_id=aplicacion.forma_pago_id)}"
        )
        centro_costo_id = centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=cuenta,
            contexto=contexto_fp,
        )
        lineas.append(
            LineaAsientoPropuesta(
                cuenta_contable_id=fp_cuenta.cuenta_contable_id,
                valor_movimiento=aplicacion.valor,
                debito_credito=naturaleza_fp,
                tercero_id=_tercero_para_cuenta(documento, cuenta),
                centro_costo_id=centro_costo_id,
                observaciones=_observaciones_forma_pago(aplicacion),
                documento_pago_id=aplicacion.documento_pago_id,
                regla_motor=_regla_motor_forma_pago(aplicacion),
            )
        )

    return lineas


def _mensaje_sin_cuenta_forma_pago(
    documento: Documento | None,
    forma_pago_id: int,
    clase_documento: int,
) -> str:
    fp = etiqueta_forma_pago(forma_pago_id=forma_pago_id)
    clase = etiqueta_clase_documento(clase_documento)
    doc = etiqueta_documento(documento) if documento is not None else "el documento"
    return (
        f"En {doc} la forma de pago {fp} no tiene cuenta contable configurada "
        f"para documentos de {clase}. "
        "Revise Contabilidad → Formas de pago / PUC."
    )


def preparar_forma_pago(ctx) -> list:
    """
    Resuelve aplicaciones y cuentas de forma de pago (fase preparación).
    """
    from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (
        CuentaFormaPagoResuelta,
    )

    documento = ctx.documento
    aplicaciones = ajustar_aplicaciones_forma_pago_con_propina(
        resolver_aplicaciones_forma_pago(documento),
        documento,
    )
    clase_cuenta = clase_documento_cuenta_forma_pago(ctx.clase_documento)
    resueltas: list[CuentaFormaPagoResuelta] = []
    for aplicacion in aplicaciones:
        fp_cuenta = first_por_clase_heredada(
            FormaPagoCuentaContable.objects.select_related("cuenta_contable"),
            clase_documento=ctx.clase_documento,
            forma_pago_id=aplicacion.forma_pago_id,
        )
        if fp_cuenta is None or fp_cuenta.cuenta_contable_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_002",
                _mensaje_sin_cuenta_forma_pago(
                    documento,
                    aplicacion.forma_pago_id,
                    clase_cuenta,
                ),
            )
        resueltas.append(
            CuentaFormaPagoResuelta(
                aplicacion=aplicacion,
                cuenta_contable_id=fp_cuenta.cuenta_contable_id,
                naturaleza_fp=ctx.naturaleza_fp,
            )
        )
    return resueltas


def validar_forma_pago(ctx) -> None:
    """
    Fase validación — forma de pago.
    """
    if getattr(ctx, "movimiento_solo_inventario", False):
        return
    if not ctx.cuentas_fp:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_001",
            (
                f"{etiqueta_documento(ctx.documento)} no tiene forma de pago para contabilizar. "
                "Indíquela en la cabecera o en el detalle de pagos."
            ),
        )
    total_fp = sum(c.aplicacion.valor for c in ctx.cuentas_fp)
    total_esperado = ctx.total_documento + total_propina_documento(ctx.documento)
    if abs(total_fp - total_esperado) > Decimal("0.01"):
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_011",
            (
                f"En {etiqueta_documento(ctx.documento)} la suma de formas de pago "
                f"({formato_importe(total_fp)}) no coincide con el total "
                f"({formato_importe(total_esperado)}). "
                "Revise los importes de cada línea de pago."
            ),
        )


def generar_lineas_forma_pago_desde_contexto(ctx) -> list[LineaAsientoPropuesta]:
    """
    Fase generación — forma de pago.
    """
    documento = ctx.documento
    clase_cuenta = clase_documento_cuenta_forma_pago(ctx.clase_documento)
    lineas: list[LineaAsientoPropuesta] = []
    for cuenta_fp in ctx.cuentas_fp:
        aplicacion = cuenta_fp.aplicacion
        cuenta = (
            FormaPagoCuentaContable.objects.filter(
                forma_pago_id=aplicacion.forma_pago_id,
                clase_documento=clase_cuenta,
            )
            .select_related("cuenta_contable")
            .first()
        )
        cuenta_obj = cuenta.cuenta_contable if cuenta else None
        contexto_fp = (
            f"En {etiqueta_documento(documento)} la forma de pago "
            f"{etiqueta_forma_pago(forma_pago_id=aplicacion.forma_pago_id)}"
        )
        centro_costo_id = centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=cuenta_obj,
            contexto=contexto_fp,
        )
        lineas.append(
            LineaAsientoPropuesta(
                cuenta_contable_id=cuenta_fp.cuenta_contable_id,
                valor_movimiento=aplicacion.valor,
                debito_credito=cuenta_fp.naturaleza_fp,
                tercero_id=_tercero_para_cuenta(documento, cuenta_obj),
                centro_costo_id=centro_costo_id,
                observaciones=_observaciones_forma_pago(aplicacion),
                documento_pago_id=aplicacion.documento_pago_id,
                regla_motor=_regla_motor_forma_pago(aplicacion),
            )
        )
    return lineas
