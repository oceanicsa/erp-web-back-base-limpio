"""Contexto compartido del motor de inventario — fase validación y fase generación.

Flujo productos / activos fijos:
1. ``preparar_contexto`` — carga ítems/AF y resuelve parametrización (solo lectura).
2. ``validar_motor_inventario`` — comprueba extractores sin generar líneas.
3. ``generar_lineas_desde_contexto`` — construye el asiento propuesto.

Flujo gastos (``modo_detalle=GASTO``, HU-04):
1. Carga gastos, forma de pago, reglas por gasto / INC global y retenciones.
2. Valida FP + retenciones + gastos.
3. Genera FP neta + retenciones + débitos gasto/IVA/INC (base al bruto).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ewoa.contabilidad.constants.herencia_clase_documento_contable import (
    es_familia_compra_gasto,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
    naturaleza_movimiento_por_clase,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.motor_reglas_contables import (
    conceptos_venta_reglas_v1,
    movimiento_inventario_contable,
    tipo_inventario_reglas_v1,
)
from ewoa.contabilidad.services.motor_reglas_contables.activo_fijo_reglas_v1 import (
    ParametrosLineaActivoFijo,
    generar_lineas_activo_fijo_desde_contexto,
    preparar_activo_fijo,
    validar_activo_fijo,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    AplicacionFormaPago,
    LineaAsientoPropuesta,
    generar_lineas_forma_pago_desde_contexto,
    preparar_forma_pago,
    validar_forma_pago,
)
from ewoa.contabilidad.services.motor_reglas_contables.gasto_reglas_v1 import (
    ParametrosLineaGasto,
    generar_lineas_contrapartida_gasto_desde_contexto,
    generar_lineas_gasto_desde_contexto,
    preparar_gastos,
    validar_gastos,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
    formato_importe,
)
from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
    ContextoRetenciones,
    ajustar_lineas_forma_pago_por_retenciones,
    generar_lineas_retenciones_desde_contexto,
    preparar_retenciones,
    validar_retenciones,
)
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.inventory.models.gasto_documento import GastoDocumento


@dataclass
class CuentaFormaPagoResuelta:
    """
    Cuenta PUC resuelta para una aplicación de forma de pago del documento.
    """

    aplicacion: AplicacionFormaPago
    cuenta_contable_id: int
    naturaleza_fp: str


@dataclass
class ContextoMotorInventario:  # pylint: disable=too-many-instance-attributes
    """Estado intermedio del motor contable (productos, AF o gastos).

    Se arma en ``preparar_contexto`` y lo consumen ``validar_*`` / ``generar_*``.
    No persiste nada: solo reúne documento, líneas y parametrización ya resuelta.
    """

    documento: Documento
    items: list[DocumentoItem]
    clase_documento: int
    clase_cuenta_ti: int
    tercero_id: int | None
    total_documento: Decimal
    naturaleza_fp: str
    movimiento_solo_inventario: bool = False
    es_modo_gasto: bool = False
    lineas_gasto: list[GastoDocumento] = field(default_factory=list)
    cuentas_fp: list[CuentaFormaPagoResuelta] = field(default_factory=list)
    retenciones: ContextoRetenciones | None = None
    params_items: list[tipo_inventario_reglas_v1.ParametrosItemTipoInventario] = field(
        default_factory=list
    )
    lineas_af: list[ActivoFijoDocumento] = field(default_factory=list)
    params_af: list[ParametrosLineaActivoFijo] = field(default_factory=list)
    params_gastos: list[ParametrosLineaGasto] = field(default_factory=list)
    cuenta_inc_gasto: PlanDeCuentas | None = None
    cuenta_icui_gasto: PlanDeCuentas | None = None
    cuenta_ibua_gasto: PlanDeCuentas | None = None
    conceptos_venta: list[conceptos_venta_reglas_v1.ConceptoVentaResuelto] = field(
        default_factory=list
    )


def _contexto_base(documento: Documento) -> ContextoMotorInventario:
    """Cabecera común: clase, naturaleza FP y total del documento.

    Lanza CTBEVT_003/004 si la clase no tiene naturaleza o el total es inválido.
    """
    tipo = documento.tipo_de_documento
    clase_documento = int(tipo.clase_documento)
    movimiento_solo_inventario = (
        movimiento_inventario_contable.documento_movimiento_solo_inventario(documento)
    )
    if movimiento_solo_inventario:
        naturaleza_fp = DebitoCreditoChoices.DEBITO
    else:
        naturaleza_fp = naturaleza_movimiento_por_clase(clase_documento)
        if not naturaleza_fp:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_003",
                "La clase de documento no tiene naturaleza contable definida.",
            )
    clase_cuenta_ti = (
        movimiento_inventario_contable.clase_parametrizacion_tipo_inventario(tipo)
    )

    total_documento = Decimal(documento.tot_gran_total or 0)
    if total_documento <= 0:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_004",
            (
                f"{etiqueta_documento(documento)} no tiene valor total "
                "para contabilizar. Verifique importes mayores a cero."
            ),
        )

    return ContextoMotorInventario(
        documento=documento,
        items=[],
        clase_documento=clase_documento,
        clase_cuenta_ti=clase_cuenta_ti,
        tercero_id=documento.tercero_id,
        total_documento=total_documento,
        naturaleza_fp=naturaleza_fp,
        movimiento_solo_inventario=movimiento_solo_inventario,
    )


def _preparar_contexto_productos(documento: Documento) -> ContextoMotorInventario:
    """Carga ``DocumentoItem`` y/o AF, valida totales y resuelve FP / retenciones / TI /
    AF.

    Flujo histórico del motor (modo detalle producto, con AF opcional).
    """
    ctx = _contexto_base(documento)

    consulta_items = DocumentoItem.objects.filter(documento=documento).select_related(
        "producto__tipo_inventario",
        "impuesto_iva",
        "impuesto_inc",
        "tercero",
    )
    items = list(consulta_items)
    lineas_af = list(ActivoFijoDocumento.objects.filter(documento=documento))
    tiene_af = bool(lineas_af)

    if not items and not tiene_af:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_005",
            (
                f"{etiqueta_documento(documento)} no tiene líneas de detalle. "
                "Agregue al menos un producto o un activo fijo antes de contabilizar."
            ),
        )

    total_items = sum(Decimal(item.tot_gran_total or 0) for item in items)
    total_af = Decimal("0")
    if tiene_af:
        total_af = sum(Decimal(linea.valor_total or 0) for linea in lineas_af)

    total_cargos_cabecera = tipo_inventario_reglas_v1.total_cargos_cabecera_documento(
        documento
    )
    total_detalle = total_items + total_af

    if total_detalle <= 0:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_006",
            (
                f"Las líneas de {etiqueta_documento(documento)} "
                "no tienen valor para contabilizar. "
                "Revise cantidades, precios o totales en productos y activos fijos."
            ),
        )
    if abs(total_detalle + total_cargos_cabecera - ctx.total_documento) > Decimal(
        "0.01"
    ):
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_007",
            (
                f"En {etiqueta_documento(documento)} el total "
                f"({formato_importe(ctx.total_documento)}) no coincide con "
                f"la suma de líneas y cargos "
                f"({formato_importe(total_detalle + total_cargos_cabecera)}). "
                "Incluye bolsas, flete y domicilio cuando aplique. "
                "Vuelva a grabar el documento o recalcule los totales."
            ),
        )

    ctx.items = items
    ctx.lineas_af = lineas_af
    ctx.cuentas_fp = preparar_forma_pago(ctx)
    ctx.retenciones = preparar_retenciones(ctx)
    ctx.params_items = (
        tipo_inventario_reglas_v1.preparar_tipo_inventario(ctx) if items else []
    )
    ctx.conceptos_venta = conceptos_venta_reglas_v1.preparar_conceptos_venta(ctx)
    return ctx


def _preparar_contexto_gastos(documento: Documento) -> ContextoMotorInventario:
    """Carga líneas ``GastoDocumento``, valida totales y resuelve FP + cuentas por
    gasto.

    Familia compra (FC, DS, NC/ND compra, nota ajuste DS). CTBEVT_075 si no aplica.
    """
    ctx = _contexto_base(documento)
    ctx.es_modo_gasto = True

    if not es_familia_compra_gasto(ctx.clase_documento):
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_075",
            (
                f"{etiqueta_documento(documento)} tiene gastos en el detalle, "
                "pero no es un documento de la familia de compra "
                "(Factura Compra, Documento Soporte o sus notas). "
                "La contabilización automática de gastos solo aplica a esa familia "
                "(mismas reglas que Factura Compra; Nota Crédito invierte)."
            ),
        )

    lineas_gasto = list(
        GastoDocumento.objects.filter(documento=documento)
        .select_related("gasto", "gasto__categoria")
        .order_by("id")
    )
    if not lineas_gasto:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_073",
            (
                f"{etiqueta_documento(documento)} no tiene gastos en el detalle. "
                "Agregue al menos un gasto antes de contabilizar."
            ),
        )

    total_lineas = sum(Decimal(linea.valor_total or 0) for linea in lineas_gasto)
    if total_lineas <= 0:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_074",
            (
                f"Los gastos de {etiqueta_documento(documento)} "
                "no tienen valor para contabilizar. "
                "Revise valor base, IVA o impuesto al consumo en el detalle."
            ),
        )
    if abs(total_lineas - ctx.total_documento) > Decimal("0.01"):
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_076",
            (
                f"En {etiqueta_documento(documento)} el total "
                f"({formato_importe(ctx.total_documento)}) no coincide con la suma "
                f"de los gastos del detalle ({formato_importe(total_lineas)}). "
                "Vuelva a grabar el documento o recalcule los totales."
            ),
        )

    ctx.lineas_gasto = lineas_gasto
    ctx.cuentas_fp = []
    ctx.retenciones = preparar_retenciones(ctx)
    return ctx


def preparar_contexto(
    documento: Documento,
    *,
    ia_gasto: bool = False,
    ia_af: bool = False,
) -> ContextoMotorInventario:
    """Punto de entrada del motor: elige flujo productos/AF o gastos según el documento.

    Usa ``Documento.es_detalle_gasto`` para no repetir la comparación de
    ``modo_detalle``. Con ``ia_gasto=True`` / ``ia_af=True`` no exige cuenta de gasto o
    activo parametrizada (contrapartida IA).
    """
    if documento.es_detalle_gasto:
        ctx = _preparar_contexto_gastos(documento)
        if ia_gasto:
            from ewoa.contabilidad.services.contabilidad_ia_gasto import (
                preparar_gastos_ia,
            )

            ctx.params_gastos = preparar_gastos_ia(ctx)
        else:
            ctx.params_gastos = preparar_gastos(ctx)
        return ctx
    ctx = _preparar_contexto_productos(documento)
    if ctx.lineas_af:
        if ia_af:
            from ewoa.contabilidad.services.contabilidad_ia_activo_fijo import (
                preparar_activo_fijo_ia,
            )

            ctx.params_af = preparar_activo_fijo_ia(ctx)
        else:
            ctx.params_af = preparar_activo_fijo(ctx)
    else:
        ctx.params_af = []
    return ctx


def validar_motor_inventario(ctx: ContextoMotorInventario) -> None:
    """Fase 1 — solo validación (no genera asiento).

    Siempre valida forma de pago. En modo gasto valida capas de gasto/IVA/INC; en modo
    producto valida retenciones, tipo de inventario y activo fijo.
    """
    if not ctx.es_modo_gasto:
        validar_forma_pago(ctx)
    if ctx.es_modo_gasto:
        validar_retenciones(ctx)
        validar_gastos(ctx)
        return
    validar_retenciones(ctx)
    if ctx.params_items:
        tipo_inventario_reglas_v1.validar_tipo_inventario(ctx)
    conceptos_venta_reglas_v1.validar_conceptos_venta(ctx)
    validar_activo_fijo(ctx)
    if not ctx.params_items and not ctx.params_af:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_005",
            "El documento no tiene ítems ni activos fijos para contabilizar.",
        )


def generar_lineas_desde_contexto(
    ctx: ContextoMotorInventario,
) -> list[LineaAsientoPropuesta]:
    """
    Fase 2 — arma las líneas del asiento propuesto tras una validación exitosa.

    Orden: FP (neta de retenciones), retenciones, luego gastos o TI + AF.
    Cuadre: |FP neta| + |retenciones| = |proceso/gasto bruto|.
    """
    lineas: list[LineaAsientoPropuesta] = []
    resultado_ret = generar_lineas_retenciones_desde_contexto(ctx)

    if ctx.es_modo_gasto:
        lineas_contrapartida = generar_lineas_contrapartida_gasto_desde_contexto(ctx)
        if resultado_ret.total_retenciones > 0:
            lineas_contrapartida = ajustar_lineas_forma_pago_por_retenciones(
                lineas_contrapartida,
                resultado_ret.total_retenciones,
            )
        lineas.extend(lineas_contrapartida)
        lineas.extend(resultado_ret.lineas)
        lineas.extend(generar_lineas_gasto_desde_contexto(ctx))
        return lineas

    lineas_fp = generar_lineas_forma_pago_desde_contexto(ctx)
    if resultado_ret.total_retenciones > 0:
        lineas_fp = ajustar_lineas_forma_pago_por_retenciones(
            lineas_fp, resultado_ret.total_retenciones
        )
    lineas.extend(lineas_fp)
    lineas.extend(resultado_ret.lineas)

    if ctx.params_items:
        lineas.extend(
            tipo_inventario_reglas_v1.generar_lineas_tipo_inventario_desde_contexto(ctx)
        )
    lineas.extend(
        conceptos_venta_reglas_v1.generar_lineas_conceptos_venta_desde_contexto(ctx)
    )
    lineas.extend(generar_lineas_activo_fijo_desde_contexto(ctx))
    return lineas
