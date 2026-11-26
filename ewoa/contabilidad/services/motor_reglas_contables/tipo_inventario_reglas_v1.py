"""
Motor de reglas v1 — tipo de inventario por capas (base, IVA, especiales,
inventario/costo).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ewoa.contabilidad.constants.devoluciones_por_tarifa_iva import (
    aplica_devoluciones_nc_por_tarifa_iva,
)
from ewoa.contabilidad.constants.herencia_clase_documento_contable import (
    es_nota_credito_contabilidad,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
    TipoInventarioTarifaIncCuentaContable,
    TipoInventarioTarifaIvaCuentaContable,
    clase_documento_cuenta_tipo_inventario,
    es_nota_venta_tipo_inventario,
    naturaleza_costo_venta_por_clase,
    naturaleza_inventario_por_clase,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.services.motor_reglas_contables.kit_inventario_costo import (
    items_explosion_kit_para_inventario_costo,
)
from ewoa.contabilidad.services.motor_reglas_contables.lookup_clase_heredada import (
    first_por_clase_heredada,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    CAPA_CONTABLE_DISPLAY,
    centro_costo_id_para_cuenta_desde_bodega_usuario,
    etiqueta_clase_documento,
    etiqueta_documento,
    etiqueta_producto_item,
    etiqueta_tipo_inventario,
    formato_importe,
    nombre_capa_impuesto,
    observaciones_tipo_inventario,
    regla_motor_tipo_inventario,
)
from ewoa.contabilidad.services.motor_reglas_contables.movimiento_inventario_contable import (
    aplica_ingreso_impuestos_linea,
    aplica_inventario_costo_linea_kit,
    naturaleza_inventario_item,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.contabilidad.utils.naturaleza_contable import naturaleza_opuesta
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import DocumentoItem
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices

FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA
FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA

CAPA_BASE = "base"
CAPA_IVA = "iva"
CAPA_INC = "inc"
CAPA_IBUA = "ibua"
CAPA_ICUI = "icui"
CAPA_LICOR = "licor"
CAPA_CIGARRILLO = "cigarrillo"
CAPA_INVENTARIO = "inventario"
CAPA_COSTO = "costo"


@dataclass(frozen=True)
class ParametrosItemTipoInventario:
    item: DocumentoItem
    registro_ti: TipoInventarioCuentaContable
    tarifa_row: TipoInventarioTarifaIvaCuentaContable
    inc_row: TipoInventarioTarifaIncCuentaContable | None = None
    aplica_inventario_costo: bool = True
    aplica_ingreso_impuestos: bool = True


def _es_mercancia(tipo_inv) -> bool:
    return int(tipo_inv.tipo_inventario) == TipoInventarioClasificacionChoices.MERCANCIA


def _aplica_impuestos_especiales(tipo_inv) -> bool:
    return _es_mercancia(tipo_inv)


def _aplica_inventario_fisico(tipo_inv) -> bool:
    return bool(tipo_inv.controla_inventario)


def _omite_capa_inventario_compra(clase_documento: int) -> bool:
    """Familia compra (FC, DS, NC/ND compra, nota ajuste DS): el costo va en proceso; no
    se asienta inventario/costo aparte.

    En FV/NC/ND venta sí se mueven inventario + costo (par que cuadra). Si en NC compra
    también se asienta inventario sin contrapartida de costo, el asiento queda
    descuadrado (p. ej. NCP con base+inventario a la misma cuenta BIENES).
    """
    clase_base = clase_documento_cuenta_tipo_inventario(int(clase_documento))
    return clase_base == FC


def _aplica_costo_venta(tipo_inv, clase_documento: int) -> bool:
    clase_base = clase_documento_cuenta_tipo_inventario(clase_documento)
    if clase_base != FV:
        return False
    if tipo_inv.es_servicio or tipo_inv.es_activo_fijo:
        return False
    return bool(tipo_inv.controla_inventario)


def _naturaleza_base_e_impuestos(naturaleza_fp: str) -> str:
    """
    Base e impuestos van al lado opuesto de forma de pago (cuadra con cartera/CxP).
    """
    return naturaleza_opuesta(naturaleza_fp)


def _naturaleza_inventario_movimiento(clase_documento: int) -> str:
    """
    FV salida CR; FC entrada DB; NC invierte; ND repite.
    """
    try:
        return naturaleza_inventario_por_clase(clase_documento)
    except ValueError as exc:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_003",
            "La clase de documento no tiene naturaleza contable definida.",
        ) from exc


def _naturaleza_costo_venta(clase_documento: int) -> str:
    try:
        return naturaleza_costo_venta_por_clase(clase_documento)
    except ValueError as exc:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_003",
            "La clase de documento no tiene naturaleza de costo de venta definida.",
        ) from exc


def cuenta_devoluciones_por_tarifa(
    registro_ti: TipoInventarioCuentaContable,
    tarifa_row: TipoInventarioTarifaIvaCuentaContable,
    *,
    clase_documento: int,
) -> PlanDeCuentas | None:
    """Devolución NC por tarifa IVA.

    En notas de venta, si la fila no tiene cuenta, usa la puente del registro. En notas
    de compra solo aplica la cuenta explícita en la fila de tarifa.
    """
    tipo_inv = registro_ti.tipo_inventario
    if not aplica_devoluciones_nc_por_tarifa_iva(tipo_inv, int(registro_ti.clase_documento)):
        if es_nota_venta_tipo_inventario(clase_documento):
            return registro_ti.cuenta_contable_devoluciones_descuentos
        return None

    cuenta = tarifa_row.cuenta_contable_devoluciones
    if cuenta is not None:
        return cuenta
    if es_nota_venta_tipo_inventario(clase_documento):
        return registro_ti.cuenta_contable_devoluciones_descuentos
    return None


def _cuenta_puente_nota_venta(
    *,
    clase_documento: int,
    registro_ti: TipoInventarioCuentaContable,
    tarifa_row: TipoInventarioTarifaIvaCuentaContable | None = None,
) -> PlanDeCuentas | None:
    """Puente de ingreso en notas de venta.

    NC → devoluciones por tarifa IVA. ND → descuentos (fallback a devoluciones).
    """
    if es_nota_credito_contabilidad(clase_documento):
        if tarifa_row is not None:
            return cuenta_devoluciones_por_tarifa(
                registro_ti,
                tarifa_row,
                clase_documento=clase_documento,
            )
        return registro_ti.cuenta_contable_devoluciones_descuentos
    return (
        registro_ti.cuenta_contable_descuentos
        or registro_ti.cuenta_contable_devoluciones_descuentos
    )


def _cuenta_capa_base(
    *,
    clase_documento: int,
    registro_ti: TipoInventarioCuentaContable,
    tarifa_row: TipoInventarioTarifaIvaCuentaContable,
) -> tuple[int | None, PlanDeCuentas | None]:
    """Cuenta de la capa base (ingreso/proceso).

    En NC/ND de venta nunca usa 4135xx: usa la cuenta puente correspondiente.
    NC compra: devolución por tarifa si está parametrizada; si no, proceso FC.
    """
    if es_nota_venta_tipo_inventario(clase_documento):
        puente = _cuenta_puente_nota_venta(
            clase_documento=clase_documento,
            registro_ti=registro_ti,
            tarifa_row=tarifa_row,
        )
        return (puente.pk if puente else None), puente
    if es_nota_credito_contabilidad(clase_documento):
        puente = cuenta_devoluciones_por_tarifa(
            registro_ti,
            tarifa_row,
            clase_documento=clase_documento,
        )
        if puente is not None:
            return puente.pk, puente
    return tarifa_row.cuenta_contable_proceso_id, tarifa_row.cuenta_contable_proceso


def _valor_base_item(item: DocumentoItem) -> Decimal:
    base = Decimal(item.tot_base or 0)
    if base > 0:
        return base
    iva = Decimal(item.tot_valor_iva or 0)
    total = Decimal(item.tot_gran_total or 0)
    if total > iva:
        return total - iva
    return total


def _costo_unitario_efectivo(item: DocumentoItem, documento) -> Decimal:
    """Costo unitario para capas inventario/costo (FV y notas).

    Prioridad: ``item.costo_unitario`` > cascada de saldos/producto
    (misma que ventas al grabar el ítem). Evita asientos sin inventario
    cuando el front no envió costo y el ítem quedó en 0.
    """
    costo_u = Decimal(item.costo_unitario or 0)
    if costo_u > 0:
        return costo_u
    if not item.producto_id or not item.bodega_id or documento is None:
        return Decimal("0")
    fecha = getattr(documento, "fecha", None)
    if fecha is None:
        return Decimal("0")
    try:
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        return DocumentoItemService._obtener_costo_producto_para_venta(
            producto_id=int(item.producto_id),
            bodega_id=int(item.bodega_id),
            fecha=fecha,
        )
    except Exception:
        return Decimal("0")


def _costo_movimiento(item: DocumentoItem, documento=None) -> Decimal:
    costo_u = _costo_unitario_efectivo(item, documento)
    return (costo_u * Decimal(item.cantidad or 0)).quantize(Decimal("0.01"))


def _tercero_id(
    documento, item: DocumentoItem, cuenta: PlanDeCuentas | None
) -> int | None:
    if cuenta is not None and cuenta.requiere_nit:
        tid = documento.tercero_id or item.tercero_id
        if tid is None:
            from ewoa.contabilidad.services.motor_reglas_contables.movimiento_inventario_contable import (  # noqa: E501
                tercero_id_fallback_nit_empresa,
            )

            tid = tercero_id_fallback_nit_empresa(documento)
        return tid
    return documento.tercero_id


def _tarifas_iva_queryset(registro: TipoInventarioCuentaContable):
    return TipoInventarioTarifaIvaCuentaContable.objects.filter(
        tipo_inventario_cuenta=registro,
    ).select_related(
        "cuenta_contable_proceso",
        "cuenta_contable_iva",
        "cuenta_contable_inventario",
        "cuenta_contable_costo",
        "cuenta_contable_devoluciones",
    )


def _resolver_tarifa_row(
    registro: TipoInventarioCuentaContable,
    item: DocumentoItem,
) -> TipoInventarioTarifaIvaCuentaContable:
    tarifa = item.impuesto_iva
    qs = _tarifas_iva_queryset(registro)
    if tarifa is not None:
        row = qs.filter(tarifa_iva_id=tarifa.pk).first()
        if row is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_030",
                (
                    f"En la {etiqueta_producto_item(item)} no hay cuenta contable configurada "
                    f'para el tipo de inventario "{registro.tipo_inventario.descripcion}" '
                    f'con tarifa de IVA "{tarifa.descripcion}". '
                    "Revise Contabilidad → Tipo de inventario / PUC."
                ),
            )
        return row

    # Empresas sin tarifa IVA por ítem: cuentas de proceso/inventario/costo desde la TI.
    row = qs.order_by("pk").first()
    if row is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_030",
            (
                f"En la {etiqueta_producto_item(item)} no hay cuentas contables de IVA "
                f'para el tipo de inventario "{registro.tipo_inventario.descripcion}". '
                "Revise Contabilidad → Tipo de inventario / PUC."
            ),
        )
    return row


def _resolver_registro_tipo_inventario(ctx, item: DocumentoItem):
    producto = item.producto
    if producto is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_008",
            (
                f"La {etiqueta_producto_item(item)} no tiene producto asociado. "
                "Revise el detalle del documento o vuelva a grabar la línea."
            ),
        )
    if producto.tipo_inventario_id is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_008",
            (
                f"El producto de la {etiqueta_producto_item(item)} no tiene tipo de inventario. "
                "Asígnelo en Inventario → Productos (por ejemplo Mercancía o Servicio)."
            ),
        )
    registro = first_por_clase_heredada(
        TipoInventarioCuentaContable.objects.select_related(
            "cuenta_contable_proceso",
            "cuenta_contable_devoluciones_descuentos",
            "cuenta_contable_descuentos",
            "cuenta_contable_ibua",
            "cuenta_contable_icui",
            "cuenta_contable_licor",
            "cuenta_contable_cigarrillo",
        ),
        clase_documento=ctx.clase_cuenta_ti,
        tipo_inventario_id=producto.tipo_inventario_id,
    )
    if registro is None:
        clase = etiqueta_clase_documento(ctx.clase_cuenta_ti)
        ti = etiqueta_tipo_inventario(producto)
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_030",
            (
                f'La empresa no tiene cuentas contables para el tipo de inventario "{ti}" '
                f"en documentos de {clase} (producto en {etiqueta_producto_item(item)}). "
                "Configure las cuentas en Contabilidad → Tipo de inventario / PUC."
            ),
        )
    return registro


def preparar_tipo_inventario(ctx) -> list[ParametrosItemTipoInventario]:
    documento = ctx.documento
    pendientes: list[
        tuple[
            DocumentoItem,
            TipoInventarioCuentaContable,
            TipoInventarioTarifaIvaCuentaContable,
            bool,
            bool,
        ]
    ] = []
    registro_ids: set[int] = set()
    item_ids: set[int] = set()

    for item in ctx.items:
        registro = _resolver_registro_tipo_inventario(ctx, item)
        tarifa_row = _resolver_tarifa_row(registro, item)
        aplica_inv_costo = aplica_inventario_costo_linea_kit(documento, item)
        aplica_ingreso = aplica_ingreso_impuestos_linea(documento, item)
        pendientes.append(
            (item, registro, tarifa_row, aplica_inv_costo, aplica_ingreso)
        )
        registro_ids.add(registro.pk)
        item_ids.add(item.pk)

    for item in items_explosion_kit_para_inventario_costo(documento):
        if item.pk in item_ids:
            continue
        registro = _resolver_registro_tipo_inventario(ctx, item)
        tarifa_row = _resolver_tarifa_row(registro, item)
        pendientes.append((item, registro, tarifa_row, True, False))
        registro_ids.add(registro.pk)
        item_ids.add(item.pk)

    inc_map: dict[tuple[int, int], TipoInventarioTarifaIncCuentaContable] = {}
    if registro_ids:
        for row in TipoInventarioTarifaIncCuentaContable.objects.filter(
            tipo_inventario_cuenta_id__in=registro_ids
        ).select_related("cuenta_contable"):
            inc_map[(row.tipo_inventario_cuenta_id, row.tarifa_inc_id)] = row

    params: list[ParametrosItemTipoInventario] = []
    for item, registro, tarifa_row, aplica_inv_costo, aplica_ingreso in pendientes:
        inc_row = None
        if item.impuesto_inc_id:
            inc_row = inc_map.get((registro.pk, item.impuesto_inc_id))
        params.append(
            ParametrosItemTipoInventario(
                item=item,
                registro_ti=registro,
                tarifa_row=tarifa_row,
                inc_row=inc_row,
                aplica_inventario_costo=aplica_inv_costo,
                aplica_ingreso_impuestos=aplica_ingreso,
            )
        )
    return params


def validar_tipo_inventario(ctx) -> None:
    """
    Fase validación — tipo inventario (parametrización ya resuelta en preparar).
    """
    if not ctx.params_items:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_005",
            "El documento no tiene ítems para contabilizar.",
        )

    total_ret = (
        ctx.retenciones.total
        if ctx.retenciones and ctx.retenciones.aplica
        else Decimal("0")
    )
    base_total = sum(
        _valor_base_item(p.item) for p in ctx.params_items if p.aplica_ingreso_impuestos
    )
    if total_ret > 0 and base_total - total_ret <= Decimal("0"):
        doc = etiqueta_documento(ctx.documento)
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_018",
            (
                f"En {doc} la base gravable ({formato_importe(base_total)}) no alcanza "
                f"para cubrir las retenciones ({formato_importe(total_ret)}). "
                "Revise los valores de retención o la base del documento."
            ),
        )

    for param in ctx.params_items:
        item = param.item
        tipo_inv = item.producto.tipo_inventario
        tarifa = item.impuesto_iva
        valor_iva = Decimal(item.tot_valor_iva or 0)

        if not param.aplica_ingreso_impuestos:
            if (
                param.aplica_inventario_costo
                and _aplica_inventario_fisico(tipo_inv)
                and not _omite_capa_inventario_compra(ctx.clase_documento)
            ):
                costo = _costo_movimiento(item, ctx.documento)
                if costo <= 0:
                    raise ContabilizarDocumentoReglaError(
                        "CTBEVT_033",
                        (
                            f"La {etiqueta_producto_item(item)} no tiene costo unitario "
                            f'para el tipo de inventario "{tipo_inv.descripcion}". '
                            "Sin costo no se asientan inventario ni costo de ventas. "
                            "Registre una compra previa, asigne costo último al producto "
                            "o vuelva a grabar la línea del documento."
                        ),
                    )
                if param.tarifa_row.cuenta_contable_inventario_id is None:
                    raise ContabilizarDocumentoReglaError(
                        "CTBEVT_030",
                        (
                            f"En la {etiqueta_producto_item(item)} falta la cuenta de inventario "
                            f'para el tipo de inventario "{tipo_inv.descripcion}". '
                            "Revise Contabilidad → Tipo de inventario / PUC."
                        ),
                    )
                if (
                    _aplica_costo_venta(tipo_inv, ctx.clase_documento)
                    and param.tarifa_row.cuenta_contable_costo_id is None
                ):
                    raise ContabilizarDocumentoReglaError(
                        "CTBEVT_030",
                        (
                            f"En la {etiqueta_producto_item(item)} falta la cuenta de costo de ventas "
                            f'para el tipo de inventario "{tipo_inv.descripcion}". '
                            "Revise Contabilidad → Tipo de inventario / PUC."
                        ),
                    )
            continue

        if tarifa and (tarifa.exento or tarifa.excluido) and valor_iva > 0:
            estado_tarifa = "exento" if tarifa.exento else "excluido"
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_032",
                (
                    f"La {etiqueta_producto_item(item)} está marcada como {estado_tarifa} "
                    f'con tarifa "{tarifa.descripcion}" pero tiene valor de IVA '
                    f"({formato_importe(valor_iva)}). "
                    "Corrija la tarifa de IVA o el valor gravado en el detalle del documento."
                ),
            )

        if (
            tarifa
            and not tarifa.exento
            and not tarifa.excluido
            and valor_iva > 0
            and param.tarifa_row.cuenta_contable_iva_id is None
        ):
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_030",
                (
                    f"En la {etiqueta_producto_item(item)} falta la cuenta contable de IVA "
                    f'para el tipo de inventario "{tipo_inv.descripcion}" '
                    f'con tarifa "{tarifa.descripcion}". '
                    "Revise Contabilidad → Tipo de inventario / PUC."
                ),
            )

        if _aplica_impuestos_especiales(tipo_inv):
            _validar_impuesto_especial(
                item, param.registro_ti, "ibua_valor", "cuenta_contable_ibua", CAPA_IBUA
            )
            _validar_impuesto_especial(
                item, param.registro_ti, "icui_valor", "cuenta_contable_icui", CAPA_ICUI
            )
            _validar_impuesto_especial(
                item,
                param.registro_ti,
                "licor_valor",
                "cuenta_contable_licor",
                CAPA_LICOR,
            )
            _validar_impuesto_especial(
                item,
                param.registro_ti,
                "cigarrillo_valor",
                "cuenta_contable_cigarrillo",
                CAPA_CIGARRILLO,
            )
            valor_inc = Decimal(item.tot_valor_inc or 0)
            if valor_inc > 0:
                if item.impuesto_inc_id is None:
                    raise ContabilizarDocumentoReglaError(
                        "CTBEVT_032",
                        (
                            f"La {etiqueta_producto_item(item)} tiene valor de INC "
                            f"({formato_importe(valor_inc)}) "
                            "pero no tiene tarifa de INC asignada. "
                            "Seleccione la tarifa de INC en el detalle del documento."
                        ),
                    )
                inc_row = param.inc_row
                if inc_row is None or inc_row.cuenta_contable_id is None:
                    tarifa_inc = (
                        getattr(item.impuesto_inc, "descripcion", None)
                        or "la tarifa indicada"
                    )
                    raise ContabilizarDocumentoReglaError(
                        "CTBEVT_032",
                        (
                            f"En la {etiqueta_producto_item(item)} falta la cuenta contable de INC "
                            f'para el tipo de inventario "{tipo_inv.descripcion}" '
                            f'con tarifa "{tarifa_inc}". '
                            "Revise Contabilidad → Tipo de inventario / PUC."
                        ),
                    )

        if (
            param.aplica_inventario_costo
            and _aplica_inventario_fisico(tipo_inv)
            and not _omite_capa_inventario_compra(ctx.clase_documento)
        ):
            costo = _costo_movimiento(item, ctx.documento)
            if costo <= 0:
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_033",
                    (
                        f"La {etiqueta_producto_item(item)} no tiene costo unitario "
                        f'para el tipo de inventario "{tipo_inv.descripcion}". '
                        "Sin costo no se asientan inventario ni costo de ventas. "
                        "Registre una compra previa, asigne costo último al producto "
                        "o vuelva a grabar la línea del documento."
                    ),
                )
            if param.tarifa_row.cuenta_contable_inventario_id is None:
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_030",
                    (
                        f"En la {etiqueta_producto_item(item)} falta la cuenta de inventario "
                        f'para el tipo de inventario "{tipo_inv.descripcion}". '
                        "Revise Contabilidad → Tipo de inventario / PUC."
                    ),
                )
            if (
                _aplica_costo_venta(tipo_inv, ctx.clase_documento)
                and param.tarifa_row.cuenta_contable_costo_id is None
            ):
                raise ContabilizarDocumentoReglaError(
                    "CTBEVT_030",
                    (
                        f"En la {etiqueta_producto_item(item)} falta la cuenta de costo de ventas "
                        f'para el tipo de inventario "{tipo_inv.descripcion}". '
                        "Revise Contabilidad → Tipo de inventario / PUC."
                    ),
                )

        if (
            es_nota_venta_tipo_inventario(ctx.clase_documento)
            and _valor_base_item(item) > 0
            and _cuenta_puente_nota_venta(
                clase_documento=ctx.clase_documento,
                registro_ti=param.registro_ti,
                tarifa_row=param.tarifa_row,
            )
            is None
        ):
            etiqueta_puente = (
                "Devoluciones"
                if es_nota_credito_contabilidad(ctx.clase_documento)
                else "Descuentos"
            )
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_030",
                (
                    f"En la {etiqueta_producto_item(item)} falta la cuenta puente de "
                    f"{etiqueta_puente} para el tipo de inventario "
                    f'"{tipo_inv.descripcion}". '
                    "Configurela en Contabilidad → Tipo de inventario / PUC "
                    "(Factura Venta), junto a Ventas e Impuestos."
                ),
            )


def _validar_impuesto_especial(item, registro, campo_valor, campo_cuenta, capa) -> None:
    valor = Decimal(getattr(item, campo_valor, 0) or 0)
    if valor <= 0:
        return
    cuenta = getattr(registro, campo_cuenta, None)
    if cuenta is None:
        impuesto = nombre_capa_impuesto(capa)
        tipo_inv = item.producto.tipo_inventario if item.producto else None
        ti_desc = (
            tipo_inv.descripcion if tipo_inv else "el tipo de inventario del producto"
        )
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_032",
            (
                f"La {etiqueta_producto_item(item)} tiene valor de {impuesto} "
                f"({formato_importe(valor)}) "
                f'pero no hay cuenta contable configurada para "{ti_desc}". '
                "Revise Contabilidad → Tipo de inventario / PUC."
            ),
        )


def _linea(
    *,
    cuenta_id: int,
    valor: Decimal,
    naturaleza: str,
    documento,
    item: DocumentoItem,
    cuenta: PlanDeCuentas | None,
    capa: str,
    tipo_inv,
) -> LineaAsientoPropuesta | None:
    if valor <= 0 or cuenta_id in (None, ""):
        return None
    capa_label = CAPA_CONTABLE_DISPLAY.get(capa, capa)
    centro_costo_id = centro_costo_id_para_cuenta_desde_bodega_usuario(
        documento=documento,
        cuenta=cuenta,
        contexto=(
            f"En {etiqueta_documento(documento)}, la {etiqueta_producto_item(item)} "
            f"(movimiento de {capa_label})"
        ),
    )
    return LineaAsientoPropuesta(
        cuenta_contable_id=cuenta_id,
        valor_movimiento=normalizar_monto_contable(valor),
        debito_credito=naturaleza,
        tercero_id=_tercero_id(documento, item, cuenta),
        centro_costo_id=centro_costo_id,
        observaciones=observaciones_tipo_inventario(
            capa=capa,
            item=item,
            producto=item.producto,
            cuenta=cuenta,
            origen_cuenta="empresa",
        ),
        documento_item_id=item.pk,
        regla_motor=regla_motor_tipo_inventario(
            capa=capa,
            item=item,
            producto=item.producto,
            origen_cuenta="empresa",
        ),
    )


def total_cargos_cabecera_documento(documento) -> Decimal:
    """Importes de cabecera incluidos en ``tot_gran_total`` pero fuera de ítems/AF.

    Mismo criterio que inventario al recalcular totales (bolsas, domicilio, flete).
    """
    total = Decimal(documento.valor_total_bolsas or 0)
    total += Decimal(documento.valor_flete or 0)
    if getattr(documento, "domicilio_activo", False):
        total += Decimal(getattr(documento, "domicilio_monto", 0) or 0)
    return total


def generar_lineas_tipo_inventario_desde_contexto(
    ctx,
) -> list[LineaAsientoPropuesta]:
    """Fase generación — capas tipo inventario.

    El ajuste por retenciones se aplica solo en forma de pago (orquestador), no se
    reduce la base de TI aquí.
    """
    documento = ctx.documento
    clase = ctx.clase_documento
    nat_capa = _naturaleza_base_e_impuestos(ctx.naturaleza_fp)
    lineas_base: list[LineaAsientoPropuesta] = []
    lineas_resto: list[LineaAsientoPropuesta] = []

    for param in ctx.params_items:
        item = param.item
        tipo_inv = item.producto.tipo_inventario
        row = param.tarifa_row
        tarifa = item.impuesto_iva

        if not param.aplica_ingreso_impuestos:
            if (
                param.aplica_inventario_costo
                and _aplica_inventario_fisico(tipo_inv)
                and not _omite_capa_inventario_compra(clase)
            ):
                costo = _costo_movimiento(item, documento)
                if costo > 0:
                    nat_inv = naturaleza_inventario_item(ctx, item)
                    linea_inv = _linea(
                        cuenta_id=row.cuenta_contable_inventario_id,
                        valor=costo,
                        naturaleza=nat_inv,
                        documento=documento,
                        item=item,
                        cuenta=row.cuenta_contable_inventario,
                        capa=CAPA_INVENTARIO,
                        tipo_inv=tipo_inv,
                    )
                    if linea_inv:
                        lineas_resto.append(linea_inv)
                    if _aplica_costo_venta(tipo_inv, clase):
                        linea_costo = _linea(
                            cuenta_id=row.cuenta_contable_costo_id,
                            valor=costo,
                            naturaleza=_naturaleza_costo_venta(clase),
                            documento=documento,
                            item=item,
                            cuenta=row.cuenta_contable_costo,
                            capa=CAPA_COSTO,
                            tipo_inv=tipo_inv,
                        )
                        if linea_costo:
                            lineas_resto.append(linea_costo)
            continue

        base = _valor_base_item(item)
        cuenta_base_id, cuenta_base = _cuenta_capa_base(
            clase_documento=clase,
            registro_ti=param.registro_ti,
            tarifa_row=row,
        )
        linea_base = _linea(
            cuenta_id=cuenta_base_id,
            valor=base,
            naturaleza=nat_capa,
            documento=documento,
            item=item,
            cuenta=cuenta_base,
            capa=CAPA_BASE,
            tipo_inv=tipo_inv,
        )
        if linea_base:
            lineas_base.append(linea_base)

        valor_iva = Decimal(item.tot_valor_iva or 0)
        if tarifa and not tarifa.exento and not tarifa.excluido and valor_iva > 0:
            linea_iva = _linea(
                cuenta_id=row.cuenta_contable_iva_id,
                valor=valor_iva,
                naturaleza=nat_capa,
                documento=documento,
                item=item,
                cuenta=row.cuenta_contable_iva,
                capa=CAPA_IVA,
                tipo_inv=tipo_inv,
            )
            if linea_iva:
                lineas_resto.append(linea_iva)

        if _aplica_impuestos_especiales(tipo_inv):
            for capa, campo_valor, cuenta_attr in (
                (CAPA_IBUA, "ibua_valor", "cuenta_contable_ibua"),
                (CAPA_ICUI, "icui_valor", "cuenta_contable_icui"),
                (CAPA_LICOR, "licor_valor", "cuenta_contable_licor"),
                (CAPA_CIGARRILLO, "cigarrillo_valor", "cuenta_contable_cigarrillo"),
            ):
                valor = Decimal(getattr(item, campo_valor, 0) or 0)
                cuenta = getattr(param.registro_ti, cuenta_attr, None)
                if valor > 0 and cuenta is not None:
                    linea = _linea(
                        cuenta_id=cuenta.pk,
                        valor=valor,
                        naturaleza=nat_capa,
                        documento=documento,
                        item=item,
                        cuenta=cuenta,
                        capa=capa,
                        tipo_inv=tipo_inv,
                    )
                    if linea:
                        lineas_resto.append(linea)

            valor_inc = Decimal(item.tot_valor_inc or 0)
            if valor_inc > 0 and item.impuesto_inc_id:
                inc_row = param.inc_row
                if inc_row and inc_row.cuenta_contable_id:
                    linea_inc = _linea(
                        cuenta_id=inc_row.cuenta_contable_id,
                        valor=valor_inc,
                        naturaleza=nat_capa,
                        documento=documento,
                        item=item,
                        cuenta=inc_row.cuenta_contable,
                        capa=CAPA_INC,
                        tipo_inv=tipo_inv,
                    )
                    if linea_inc:
                        lineas_resto.append(linea_inc)

        if (
            param.aplica_inventario_costo
            and _aplica_inventario_fisico(tipo_inv)
            and not _omite_capa_inventario_compra(clase)
        ):
            costo = _costo_movimiento(item, documento)
            if costo > 0:
                nat_inv = naturaleza_inventario_item(ctx, item)
                linea_inv = _linea(
                    cuenta_id=row.cuenta_contable_inventario_id,
                    valor=costo,
                    naturaleza=nat_inv,
                    documento=documento,
                    item=item,
                    cuenta=row.cuenta_contable_inventario,
                    capa=CAPA_INVENTARIO,
                    tipo_inv=tipo_inv,
                )
                if linea_inv:
                    lineas_resto.append(linea_inv)

                if _aplica_costo_venta(tipo_inv, clase):
                    linea_costo = _linea(
                        cuenta_id=row.cuenta_contable_costo_id,
                        valor=costo,
                        naturaleza=_naturaleza_costo_venta(clase),
                        documento=documento,
                        item=item,
                        cuenta=row.cuenta_contable_costo,
                        capa=CAPA_COSTO,
                        tipo_inv=tipo_inv,
                    )
                    if linea_costo:
                        lineas_resto.append(linea_costo)

    return lineas_base + lineas_resto
