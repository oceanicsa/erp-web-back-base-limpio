"""
Motor de reglas v1 — retenciones por tercero (Retefuente / Rete ICA).

Segundo extractor del motor de inventario (después de forma de pago).

- ``es_declarante`` se lee del tercero del documento.
- ``tipo_operacion`` (compras / servicios / honorarios / arrendamiento): cabecera
  ``inm_documento.tipo_operacion`` o, si es null, ``concepto_compra`` del tipo de
  inventario en los ítems.
- Montos ``tot_valor_retefuente`` y ``tot_valor_reteica`` vienen del documento
  (calculados al grabar; este motor solo asienta).
- En cada línea RF/RI del asiento se registran también ``tarifa_origen``,
  ``base_tarifa_origen`` y ``valor_tarifa_origen`` (desde ``DocumentoImpuesto``
  o derivadas de la base prorrateada) para certificados de retención.
- **RF (retefuente):** cuentas por detalle —
  - productos: ``TipoInventarioRetencionCuentaContable`` (grupo × clase FC/FV ×
    declarante/no);
  - gastos (familia compra FC/DS/notas): ``GastoRetencionCuentaContable``.
  El total de cabecera se prorratea por base de cada grupo/gasto **con**
  parametrización de retención (los no parametrizados se omiten, igual que
  en el orquestador).
- **RI (reteICA):** cuenta global en ``ConfigReteIcaEmpresa``
  (``cuenta_reteica_fc`` / ``cuenta_reteica_fv``). Fallback legado a cuentas RI
  del param de grupo/gasto si la global aún no está configurada.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db.models import QuerySet, Sum

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.config_rete_ica import ConfigReteIcaEmpresa
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    CLASES_DOCUMENTO_RETENCION_MOTOR,
    TipoInventarioRetencionCuentaContable,
    clase_documento_cuenta_retencion,
    naturaleza_retencion_por_clase,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.services.motor_reglas_contables.lookup_clase_heredada import (
    first_por_clase_heredada,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
    etiqueta_producto_item,
    formato_importe,
    observaciones_retencion,
    primer_item_sin_tipo_inventario,
    regla_motor_retencion,
)
from ewoa.contabilidad.services.resolver_pct_ica import obtener_o_crear_config_empresa
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem

CLAVE_RETEFUENTE = "retefuente"
CLAVE_RETEICA = "reteica"

ORIGEN_GRUPO = "grupo"
ORIGEN_GASTO = "gasto"
ORIGEN_EMPRESA = "empresa"

FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA
DS = TipoDocumentoConstants.CLASE_DOC_SOPORTE


@dataclass(frozen=True)
class ResultadoRetencionesTerceros:
    lineas: list[LineaAsientoPropuesta]
    total_retenciones: Decimal


@dataclass(frozen=True)
class LineaRetencionPlan:
    """Una línea de asiento de retención ya resuelta (cuenta + monto + base/tarifa)."""

    clave: str
    valor: Decimal
    cuenta_id: int
    origen: str
    referencia_id: int | None = None
    etiqueta: str = ""
    tarifa: Decimal = Decimal("0")
    base: Decimal = Decimal("0")
    valor_tarifa: Decimal = Decimal("0")


_Q6 = Decimal("0.000001")


def _q6(valor: Decimal | int | str | None) -> Decimal:
    return Decimal(str(valor or 0)).quantize(_Q6, rounding=ROUND_HALF_UP)


def _tarifa_derivada(clave: str, valor: Decimal, base: Decimal) -> Decimal:
    """Tarifa coherente con base × tarifa = valor (RF %; RI por mil)."""
    if base <= 0 or valor <= 0:
        return Decimal("0")
    if clave == CLAVE_RETEICA:
        return _q6(valor * Decimal("1000") / base)
    return _q6(valor * Decimal("100") / base)


def _resolver_tarifa_base_plan(
    plan: LineaRetencionPlan,
    impuesto: Any | None,
    *,
    base_fallback: Decimal = Decimal("0"),
) -> tuple[Decimal, Decimal, Decimal]:
    """
    Devuelve (tarifa, base, valor_tarifa) para el asiento.

    Preferencia: ``DocumentoImpuesto`` (cálculo del orquestador).
    ReteICA en impuesto guarda el % (p. ej. 0.966); el asiento/certificado
    usa por mil (9.66) → ``porcentaje * 10``.
    """
    if impuesto is not None:
        base = _q6(getattr(impuesto, "base", 0))
        pct = _q6(getattr(impuesto, "porcentaje", 0))
        valor_t = _q6(getattr(impuesto, "valor", 0)) or plan.valor
        if plan.clave == CLAVE_RETEICA:
            tarifa = _q6(pct * Decimal("10"))
        else:
            tarifa = pct
        if base <= 0 and base_fallback > 0:
            base = _q6(base_fallback)
        if tarifa <= 0 and base > 0:
            tarifa = _tarifa_derivada(plan.clave, plan.valor, base)
        return tarifa, base, valor_t

    base = _q6(plan.base) if plan.base > 0 else _q6(base_fallback)
    tarifa = (
        _q6(plan.tarifa)
        if plan.tarifa > 0
        else _tarifa_derivada(plan.clave, plan.valor, base)
    )
    valor_t = _q6(plan.valor_tarifa) if plan.valor_tarifa > 0 else plan.valor
    return tarifa, base, valor_t


def _enriquecer_plan_retenciones(
    documento: Documento, plan: list[LineaRetencionPlan]
) -> list[LineaRetencionPlan]:
    """Copia tarifa/base desde ``inm_documento_impuesto`` (o deriva si no hay detalle)."""
    from ewoa.inventory.models.documento_impuesto import (
        DocumentoImpuesto,
        TipoDocumentoImpuestoChoices,
    )

    rows = list(
        DocumentoImpuesto.objects.filter(documento_id=documento.pk).order_by("id")
    )
    by_rf_grupo = {
        r.grupo_id: r
        for r in rows
        if r.tipo == TipoDocumentoImpuestoChoices.RETEFUENTE and r.grupo_id
    }
    by_rf_gasto = {
        r.gasto_id: r
        for r in rows
        if r.tipo == TipoDocumentoImpuestoChoices.RETEFUENTE and r.gasto_id
    }
    rf_sin_ref = [
        r
        for r in rows
        if r.tipo == TipoDocumentoImpuestoChoices.RETEFUENTE
        and not r.grupo_id
        and not r.gasto_id
    ]
    ri_rows = [r for r in rows if r.tipo == TipoDocumentoImpuestoChoices.RETEICA]

    base_rf_plan = sum(
        (_q6(p.base) for p in plan if p.clave == CLAVE_RETEFUENTE and p.base > 0),
        Decimal("0"),
    )
    n_rf = sum(1 for p in plan if p.clave == CLAVE_RETEFUENTE)

    enriquecido: list[LineaRetencionPlan] = []
    for p in plan:
        impuesto = None
        base_fb = _q6(p.base)
        if p.clave == CLAVE_RETEFUENTE:
            if p.origen == ORIGEN_GRUPO and p.referencia_id is not None:
                impuesto = by_rf_grupo.get(p.referencia_id)
            elif p.origen == ORIGEN_GASTO and p.referencia_id is not None:
                impuesto = by_rf_gasto.get(p.referencia_id)
            if impuesto is None and n_rf == 1 and len(rf_sin_ref) == 1:
                impuesto = rf_sin_ref[0]
        elif p.clave == CLAVE_RETEICA:
            if len(ri_rows) == 1:
                impuesto = ri_rows[0]
            elif ri_rows:
                # Varias filas RI (raro): agregar base/valor; tarifa del primero.
                base_sum = sum((_q6(r.base) for r in ri_rows), Decimal("0"))
                valor_sum = sum((_q6(r.valor) for r in ri_rows), Decimal("0"))
                pct = _q6(ri_rows[0].porcentaje)
                impuesto = type(
                    "ImpuestoAgregado",
                    (),
                    {
                        "base": base_sum,
                        "porcentaje": pct,
                        "valor": valor_sum,
                    },
                )()
            if base_fb <= 0:
                base_fb = base_rf_plan
            if base_fb <= 0:
                base_fb = _q6(documento.tot_gran_total) - _q6(documento.tot_valor_iva)
                if base_fb < 0:
                    base_fb = Decimal("0")

        tarifa, base, valor_t = _resolver_tarifa_base_plan(
            p, impuesto, base_fallback=base_fb
        )
        enriquecido.append(replace(p, tarifa=tarifa, base=base, valor_tarifa=valor_t))
    return enriquecido


@dataclass
class ContextoRetenciones:
    aplica: bool
    valor_rf: Decimal = Decimal("0")
    valor_ri: Decimal = Decimal("0")
    total: Decimal = Decimal("0")
    tipo_operacion: int | None = None
    es_declarante: bool = False
    aplica_rf: bool = False
    aplica_ri: bool = False
    tipo_inv_id: int | None = None
    grupo_id: int | None = None
    # Compat: param del grupo dominante (tests / mensajes legacy).
    param: TipoInventarioRetencionCuentaContable | None = None
    montos: list[tuple[str, Decimal]] | None = None
    naturaleza: str = ""
    plan_lineas: list[LineaRetencionPlan] = field(default_factory=list)
    modo_gasto: bool = False

    @property
    def total_retenciones(self) -> Decimal:
        return self.total


def resolver_tipo_operacion(
    documento: Documento, items: list[DocumentoItem] | QuerySet[DocumentoItem]
) -> int:
    """
    CA-02: tipo de operación explícito en documento o único concepto en ítems.
    """
    if documento.tipo_operacion is not None:
        valor = int(documento.tipo_operacion)
        if valor == ConceptoCompraChoices.NINGUNO:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_014",
                (
                    f"En {etiqueta_documento(documento)} el tipo de operación está en "
                    '"Ninguno". Indique si es compras, servicios, honorarios o arrendamientos '
                    "en la cabecera del documento."
                ),
            )
        return valor

    conceptos: set[int] = set()
    ejemplos_por_concepto: dict[int, str] = {}
    for item in items:
        producto = item.producto
        if producto is None or producto.tipo_inventario_id is None:
            continue
        concepto = int(producto.tipo_inventario.concepto_compra)
        if concepto != ConceptoCompraChoices.NINGUNO:
            conceptos.add(concepto)
            if concepto not in ejemplos_por_concepto:
                ejemplos_por_concepto[concepto] = etiqueta_producto_item(item)

    if not conceptos:
        item_sin_ti = primer_item_sin_tipo_inventario(list(items))
        if item_sin_ti is not None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_008",
                (
                    f"El producto de la {etiqueta_producto_item(item_sin_ti)} no tiene tipo de inventario. "
                    "Asígnelo en Inventario → Productos antes de contabilizar retenciones."
                ),
            )
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_014",
            (
                f"En {etiqueta_documento(documento)} no se pudo determinar el tipo de operación "
                "para retenciones. En Facturación → Productos → Tipos de Inventarios "
                "(tabla Tipos de inventario), edite el tipo de inventario de los productos "
                "y asigne el campo Concepto compra "
                "(compras, servicios, honorarios o arrendamientos)."
            ),
        )
    if len(conceptos) > 1:
        detalle = "; ".join(
            f"{ConceptoCompraChoices(c).label} (ej. {ejemplos_por_concepto[c]})"
            for c in sorted(conceptos)
        )
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_015",
            (
                f"En {etiqueta_documento(documento)} hay productos con tipos de operación distintos: "
                f"{detalle}. En Facturación → Productos → Tipos de Inventarios "
                "(tabla Tipos de inventario), unifique el campo Concepto compra "
                "o separe el documento."
            ),
        )
    return conceptos.pop()


def _tipo_inventario_dominante_id(items_qs: QuerySet[DocumentoItem]) -> int:
    agregados = list(
        items_qs.values("producto__tipo_inventario_id").annotate(
            total=Sum("tot_gran_total")
        )
    )
    if not agregados:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_005",
            "El documento no tiene ítems para contabilizar.",
        )
    mejor = max(agregados, key=lambda row: Decimal(row["total"] or 0))
    tipo_inv_id = mejor["producto__tipo_inventario_id"]
    if tipo_inv_id is None:
        item_sin_ti = primer_item_sin_tipo_inventario(list(items_qs))
        if item_sin_ti is not None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_008",
                (
                    f"El producto de la {etiqueta_producto_item(item_sin_ti)} no tiene tipo de inventario. "
                    "Asígnelo en Inventario → Productos."
                ),
            )
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_008",
            "Hay líneas del documento sin tipo de inventario en el producto.",
        )
    return int(tipo_inv_id)


def retenciones_aplicables(
    clase_documento: int,
    es_declarante: bool,
    tipo_operacion: int,
) -> tuple[bool, bool]:
    """
    Devuelve (aplica_retefuente, aplica_reteica) según tabla de reglas terceros.

    NC/ND usan las mismas reglas de aplicabilidad del documento base (FV/FC).
    Doc soporte sigue las mismas reglas de compra (FC).
    """
    clase_base = clase_documento_cuenta_retencion(clase_documento)
    if clase_base == FV:
        return True, es_declarante
    if clase_base == FC:
        if es_declarante and tipo_operacion == ConceptoCompraChoices.COMPRAS:
            return True, False
        return True, True
    return False, False


def _obtener_param_retencion(
    *,
    grupo_id: int,
    clase_documento: int,
) -> TipoInventarioRetencionCuentaContable | None:
    """Resuelve parametrización por grupo; NC/ND/DS heredan cuentas de FV/FC."""
    return first_por_clase_heredada(
        TipoInventarioRetencionCuentaContable.objects.select_related(
            "grupo",
            "cuenta_retefuente_declarante",
            "cuenta_retefuente_no_declarante",
            "cuenta_reteica_declarante",
            "cuenta_reteica_no_declarante",
        ),
        clase_documento=clase_documento,
        grupo_id=grupo_id,
    )


def _obtener_param_retencion_gasto(
    gasto_id: int,
) -> GastoRetencionCuentaContable | None:
    return (
        GastoRetencionCuentaContable.objects.filter(gasto_id=gasto_id)
        .select_related(
            "gasto",
            "cuenta_retefuente_declarante",
            "cuenta_retefuente_no_declarante",
            "cuenta_reteica_declarante",
            "cuenta_reteica_no_declarante",
        )
        .first()
    )


def _naturaleza_retencion(clase_documento: int) -> str:
    """
    Naturaleza del asiento RF/RI.

    NC invierte respecto al base FV/FC; ND la repite.
    """
    try:
        return naturaleza_retencion_por_clase(clase_documento)
    except ValueError as exc:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_003",
            "La clase de documento no tiene naturaleza contable definida.",
        ) from exc


def _cuenta_rf_de_param(param: Any, es_declarante: bool) -> int | None:
    cuenta = (
        param.cuenta_retefuente_declarante
        if es_declarante
        else param.cuenta_retefuente_no_declarante
    )
    return cuenta.pk if cuenta else None


def _cuenta_ri_de_param(param: Any, es_declarante: bool) -> int | None:
    """Fallback legado: RI en param grupo/gasto."""
    cuenta = (
        param.cuenta_reteica_declarante
        if es_declarante
        else param.cuenta_reteica_no_declarante
    )
    return cuenta.pk if cuenta else None


def _cuenta_retencion(
    param: TipoInventarioRetencionCuentaContable,
    clave: str,
    es_declarante: bool,
) -> int | None:
    """Compat tests / callers antiguos (una sola param de grupo)."""
    if clave == CLAVE_RETEFUENTE:
        return _cuenta_rf_de_param(param, es_declarante)
    if clave == CLAVE_RETEICA:
        return _cuenta_ri_de_param(param, es_declarante)
    return None


def _prorratear_por_bases(
    bases: dict[int, Decimal], total_asignar: Decimal
) -> dict[int, Decimal]:
    """Reparte ``total_asignar`` proporcional a ``bases`` (centavos)."""
    if total_asignar <= 0 or not bases:
        return {}
    total_base = sum(bases.values(), Decimal("0"))
    if total_base <= 0:
        return {}
    keys = list(bases.keys())
    out: dict[int, Decimal] = {}
    restante = total_asignar.quantize(Decimal("0.01"))
    for i, key in enumerate(keys):
        if i == len(keys) - 1:
            parte = restante
        else:
            parte = (total_asignar * bases[key] / total_base).quantize(Decimal("0.01"))
            restante -= parte
        if parte > 0:
            out[key] = parte
    return out


def _bases_rf_por_grupo(items: list[DocumentoItem]) -> dict[int, Decimal]:
    totales: dict[int, Decimal] = {}
    for item in items:
        grupo_id = item.producto.grupo_id if item.producto else None
        if grupo_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_008",
                (
                    f"El producto de la {etiqueta_producto_item(item)} no tiene grupo de producto. "
                    "Asígnelo en Inventario → Productos."
                ),
            )
        base = Decimal(item.tot_base or 0)
        if base <= 0:
            base = Decimal(item.tot_gran_total or 0) - Decimal(item.tot_valor_iva or 0)
        if base < 0:
            base = Decimal("0")
        totales[grupo_id] = totales.get(grupo_id, Decimal("0")) + base
    if not totales:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_005",
            "El documento no tiene ítems para contabilizar.",
        )
    return totales


def _bases_rf_por_gasto(lineas_gasto) -> dict[int, Decimal]:
    totales: dict[int, Decimal] = {}
    for linea in lineas_gasto:
        gasto_id = linea.gasto_id
        if gasto_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_073",
                "Hay una línea de gasto sin catálogo de gasto asociado.",
            )
        base = Decimal(linea.valor_base or 0)
        if base < 0:
            base = Decimal("0")
        totales[gasto_id] = totales.get(gasto_id, Decimal("0")) + base
    if not totales:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_073",
            "El documento no tiene gastos en el detalle.",
        )
    return totales


def _resolver_cuenta_ri_global(
    *,
    clase_documento: int,
    es_declarante: bool,
    param_fallback: Any | None,
) -> tuple[int | None, str]:
    """
    Preferencia: cuenta global empresa. Fallback: RI del param grupo/gasto.
    Devuelve (cuenta_id, origen).
    """
    config: ConfigReteIcaEmpresa = obtener_o_crear_config_empresa()
    cuenta = config.cuenta_reteica_para_clase(clase_documento)
    if cuenta is not None:
        return cuenta.pk, ORIGEN_EMPRESA
    if param_fallback is not None:
        cuenta_id = _cuenta_ri_de_param(param_fallback, es_declarante)
        if cuenta_id is not None:
            return cuenta_id, ORIGEN_GRUPO
    return None, ORIGEN_EMPRESA


def _observaciones_retencion(
    clave: str,
    tipo_operacion: int,
    es_declarante: bool,
    cuenta_empresa: bool,
) -> str:
    tipo_op = ConceptoCompraChoices(tipo_operacion).label
    return observaciones_retencion(
        tipo_retencion=clave,
        tipo_operacion=tipo_op,
        declarante="sí" if es_declarante else "no",
        cuenta=None,
    )


def _regla_motor_retencion_plan(
    plan: LineaRetencionPlan, *, tipo_operacion: int, es_declarante: bool
) -> dict:
    tipo_op = (
        str(ConceptoCompraChoices(tipo_operacion).label) if tipo_operacion else None
    )
    return regla_motor_retencion(
        tipo_retencion=plan.clave,
        tipo_operacion=tipo_op,
        declarante="sí" if es_declarante else "no",
        grupo_id=plan.referencia_id if plan.origen == ORIGEN_GRUPO else None,
        gasto_id=plan.referencia_id if plan.origen == ORIGEN_GASTO else None,
        origen=plan.origen,
    )


def _nombre_gasto(gasto_id: int) -> str:
    from ewoa.inventory.models.gasto import Gasto

    gasto = Gasto.objects.filter(pk=gasto_id).only("nombre", "codigo").first()
    if gasto is None:
        return f"gasto {gasto_id}"
    return (
        (gasto.nombre or "").strip()
        or (gasto.codigo or "").strip()
        or f"gasto {gasto_id}"
    )


def _descripcion_grupo(grupo_id: int) -> str:
    from ewoa.inventory.models.grupo import Grupo

    grupo = Grupo.objects.filter(pk=grupo_id).only("descripcion").first()
    if grupo is None:
        return f"grupo {grupo_id}"
    return (grupo.descripcion or "").strip() or f"grupo {grupo_id}"


def _construir_plan_rf_grupos(
    *,
    items: list[DocumentoItem],
    clase_documento: int,
    es_declarante: bool,
    valor_rf: Decimal,
) -> tuple[
    list[LineaRetencionPlan], TipoInventarioRetencionCuentaContable | None, int | None
]:
    """
    Prorratea RF solo entre grupos con param de retención.

    Productos cuyo grupo no está parametrizado no participan de la base ni
    bloquean la contabilización (alineado al orquestador).
    """
    bases_todas = _bases_rf_por_grupo(items)
    bases: dict[int, Decimal] = {}
    params_por_grupo: dict[int, TipoInventarioRetencionCuentaContable] = {}
    for grupo_id, base in bases_todas.items():
        param = _obtener_param_retencion(
            grupo_id=grupo_id, clase_documento=clase_documento
        )
        if param is None:
            continue
        bases[grupo_id] = base
        params_por_grupo[grupo_id] = param

    if valor_rf > 0 and not bases:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_016",
            (
                "Hay retefuente en el documento pero ningún grupo de producto "
                "tiene parametrización de retención. Configure Contabilidad → "
                "Parámetros → Terceros para los grupos del detalle."
            ),
        )

    partes = _prorratear_por_bases(bases, valor_rf)
    if valor_rf > 0 and not partes:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_016",
            (
                "No se pudo prorratear la retefuente: las bases de los productos "
                "parametrizados son cero. Revise tot_base / totales de ítems."
            ),
        )
    plan: list[LineaRetencionPlan] = []
    param_dominante: TipoInventarioRetencionCuentaContable | None = None
    grupo_dominante: int | None = None
    if bases:
        grupo_dominante = max(bases, key=bases.get)
        param_dominante = params_por_grupo.get(grupo_dominante)

    for grupo_id, monto in partes.items():
        param = params_por_grupo.get(grupo_id)
        if param is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_016",
                (
                    "En el documento no hay parametrización de retefuente "
                    f'para el grupo de producto "{_descripcion_grupo(grupo_id)}". '
                    "Configure las cuentas en Contabilidad → Parámetros → Terceros."
                ),
            )
        cuenta_id = _cuenta_rf_de_param(param, es_declarante)
        if cuenta_id is None:
            declarante_txt = "declarante" if es_declarante else "no declarante"
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_016",
                (
                    f"Falta la cuenta de retefuente ({declarante_txt}) para el grupo "
                    f'"{getattr(param.grupo, "descripcion", None) or _descripcion_grupo(grupo_id)}". '
                    "Revise Contabilidad → Parámetros → Terceros."
                ),
            )
        etiqueta = getattr(param.grupo, "descripcion", "") or _descripcion_grupo(
            grupo_id
        )
        base_grupo = _q6(bases.get(grupo_id, Decimal("0")))
        plan.append(
            LineaRetencionPlan(
                clave=CLAVE_RETEFUENTE,
                valor=monto,
                cuenta_id=cuenta_id,
                origen=ORIGEN_GRUPO,
                referencia_id=grupo_id,
                etiqueta=etiqueta,
                base=base_grupo,
                tarifa=_tarifa_derivada(CLAVE_RETEFUENTE, monto, base_grupo),
                valor_tarifa=monto,
            )
        )
    return plan, param_dominante, grupo_dominante


def _construir_plan_rf_gastos(
    *,
    lineas_gasto,
    es_declarante: bool,
    valor_rf: Decimal,
) -> tuple[list[LineaRetencionPlan], Any | None]:
    """
    Prorratea RF solo entre gastos con param individual de retención.

    Gastos sin param no participan de la base ni bloquean la contabilización.
    """
    bases_todas = _bases_rf_por_gasto(lineas_gasto)
    bases: dict[int, Decimal] = {}
    params_por_gasto: dict[int, GastoRetencionCuentaContable] = {}
    for gasto_id, base in bases_todas.items():
        param = _obtener_param_retencion_gasto(gasto_id)
        if param is None:
            continue
        bases[gasto_id] = base
        params_por_gasto[gasto_id] = param

    if valor_rf > 0 and not bases:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_016",
            (
                "Hay retefuente en el documento pero ningún gasto del detalle "
                "tiene parametrización de retención. Configure Contabilidad → "
                "Parámetros → Gastos (retención)."
            ),
        )

    partes = _prorratear_por_bases(bases, valor_rf)
    if valor_rf > 0 and not partes:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_016",
            (
                "No se pudo prorratear la retefuente: las bases de los gastos "
                "parametrizados son cero. Revise valor_base del detalle."
            ),
        )
    plan: list[LineaRetencionPlan] = []
    param_fallback = None
    gasto_dominante = max(bases, key=bases.get) if bases else None
    if gasto_dominante is not None:
        param_fallback = params_por_gasto.get(gasto_dominante)

    for gasto_id, monto in partes.items():
        param = params_por_gasto.get(gasto_id)
        if param is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_016",
                (
                    "No hay parametrización de retefuente para el gasto "
                    f'"{_nombre_gasto(gasto_id)}". '
                    "Configure Contabilidad → Parámetros → Gastos (retención)."
                ),
            )
        cuenta_id = _cuenta_rf_de_param(param, es_declarante)
        if cuenta_id is None:
            declarante_txt = "declarante" if es_declarante else "no declarante"
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_016",
                (
                    f"Falta la cuenta de retefuente ({declarante_txt}) para el gasto "
                    f'"{getattr(param.gasto, "nombre", None) or _nombre_gasto(gasto_id)}".'
                ),
            )
        etiqueta = getattr(param.gasto, "nombre", "") or _nombre_gasto(gasto_id)
        base_gasto = _q6(bases.get(gasto_id, Decimal("0")))
        plan.append(
            LineaRetencionPlan(
                clave=CLAVE_RETEFUENTE,
                valor=monto,
                cuenta_id=cuenta_id,
                origen=ORIGEN_GASTO,
                referencia_id=gasto_id,
                etiqueta=etiqueta,
                base=base_gasto,
                tarifa=_tarifa_derivada(CLAVE_RETEFUENTE, monto, base_gasto),
                valor_tarifa=monto,
            )
        )
    return plan, param_fallback


def preparar_retenciones(ctx) -> ContextoRetenciones:
    """
    Fase preparar — lee totales de cabecera y arma el plan de cuentas RF/RI.

    No calcula montos: solo resuelve cuentas (grupo/gasto + RI global) y
    prorratea el total RF por bases. Si no hay montos → ``aplica=False``.
    """
    documento = ctx.documento
    clase_documento = ctx.clase_documento
    if clase_documento not in CLASES_DOCUMENTO_RETENCION_MOTOR:
        return ContextoRetenciones(aplica=False)

    valor_rf = Decimal(documento.tot_valor_retefuente or 0)
    valor_ri = Decimal(documento.tot_valor_reteica or 0)
    if valor_rf <= 0 and valor_ri <= 0:
        return ContextoRetenciones(aplica=False)

    if documento.tercero_id is None:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_013",
            (
                f"En {etiqueta_documento(documento)} hay retenciones pero no hay tercero en la cabecera. "
                "Asigne el cliente o proveedor antes de contabilizar."
            ),
        )

    es_declarante = bool(documento.tercero.es_declarante)
    modo_gasto = bool(getattr(ctx, "es_modo_gasto", False))

    if modo_gasto:
        tipo_operacion = (
            int(documento.tipo_operacion)
            if documento.tipo_operacion is not None
            else ConceptoCompraChoices.SERVICIOS
        )
        if tipo_operacion == ConceptoCompraChoices.NINGUNO:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_014",
                (
                    f"En {etiqueta_documento(documento)} el tipo de operación está en "
                    '"Ninguno". Indique compras, servicios, honorarios o arrendamientos '
                    "en la cabecera antes de contabilizar retenciones."
                ),
            )
    else:
        tipo_operacion = resolver_tipo_operacion(documento, ctx.items)

    aplica_rf, aplica_ri = retenciones_aplicables(
        clase_documento, es_declarante, tipo_operacion
    )

    plan: list[LineaRetencionPlan] = []
    param_dominante = None
    grupo_id = None
    param_ri_fallback = None

    if aplica_rf and valor_rf > 0:
        if modo_gasto:
            plan_rf, param_ri_fallback = _construir_plan_rf_gastos(
                lineas_gasto=ctx.lineas_gasto,
                es_declarante=es_declarante,
                valor_rf=valor_rf,
            )
            plan.extend(plan_rf)
        else:
            plan_rf, param_dominante, grupo_id = _construir_plan_rf_grupos(
                items=ctx.items,
                clase_documento=clase_documento,
                es_declarante=es_declarante,
                valor_rf=valor_rf,
            )
            plan.extend(plan_rf)
            param_ri_fallback = param_dominante

    if aplica_ri and valor_ri > 0:
        cuenta_ri_id, origen_ri = _resolver_cuenta_ri_global(
            clase_documento=clase_documento,
            es_declarante=es_declarante,
            param_fallback=param_ri_fallback,
        )
        # Si no hay fallback aún (solo RI sin RF), intentar grupo/gasto dominante.
        if cuenta_ri_id is None and not modo_gasto and ctx.items:
            bases = _bases_rf_por_grupo(ctx.items)
            gid = max(bases, key=bases.get)
            grupo_id = grupo_id or gid
            param_dominante = param_dominante or _obtener_param_retencion(
                grupo_id=gid, clase_documento=clase_documento
            )
            cuenta_ri_id, origen_ri = _resolver_cuenta_ri_global(
                clase_documento=clase_documento,
                es_declarante=es_declarante,
                param_fallback=param_dominante,
            )
        elif cuenta_ri_id is None and modo_gasto and ctx.lineas_gasto:
            bases = _bases_rf_por_gasto(ctx.lineas_gasto)
            gid = max(bases, key=bases.get)
            param_ri_fallback = _obtener_param_retencion_gasto(gid)
            cuenta_ri_id, origen_ri = _resolver_cuenta_ri_global(
                clase_documento=clase_documento,
                es_declarante=es_declarante,
                param_fallback=param_ri_fallback,
            )

        if cuenta_ri_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_016",
                (
                    f"En {etiqueta_documento(documento)} falta la cuenta contable global "
                    "de reteICA. Configure Contabilidad → Parámetros → ReteICA "
                    "(cuenta compra FC/DS o venta FV)."
                ),
            )
        plan.append(
            LineaRetencionPlan(
                clave=CLAVE_RETEICA,
                valor=valor_ri.quantize(Decimal("0.01")),
                cuenta_id=cuenta_ri_id,
                origen=origen_ri,
                referencia_id=None,
                etiqueta="reteICA empresa",
            )
        )

    plan = _enriquecer_plan_retenciones(documento, plan)

    montos: list[tuple[str, Decimal]] = []
    if aplica_rf and valor_rf > 0:
        montos.append((CLAVE_RETEFUENTE, valor_rf))
    if aplica_ri and valor_ri > 0:
        montos.append((CLAVE_RETEICA, valor_ri))
    total = sum((m[1] for m in montos), Decimal("0"))

    return ContextoRetenciones(
        aplica=True,
        valor_rf=valor_rf,
        valor_ri=valor_ri,
        total=total,
        tipo_operacion=tipo_operacion,
        es_declarante=es_declarante,
        aplica_rf=aplica_rf,
        aplica_ri=aplica_ri,
        tipo_inv_id=None,
        grupo_id=grupo_id,
        param=param_dominante,
        montos=montos,
        naturaleza=_naturaleza_retencion(clase_documento),
        plan_lineas=plan,
        modo_gasto=modo_gasto,
    )


def validar_retenciones(ctx) -> None:
    """
    Fase validar — exige cuentas cuando hay montos RF/RI aplicables.

    Lanza ``ContabilizarDocumentoReglaError`` (CTBEVT_013…018) si falta
    parametrización o tercero.
    """
    ret = ctx.retenciones
    if ret is None or not ret.aplica:
        return

    if ret.valor_rf > 0 and not ret.aplica_rf:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_017",
            (
                f"En {etiqueta_documento(ctx.documento)} hay valor de retefuente "
                f"({formato_importe(ret.valor_rf)}) "
                f"pero no aplica para el tipo de operación "
                f'"{ConceptoCompraChoices(ret.tipo_operacion).label}" '
                f'({"declarante" if ret.es_declarante else "no declarante"}). '
                "Revise el tercero, el tipo de operación o los valores de retención."
            ),
        )
    if ret.valor_ri > 0 and not ret.aplica_ri:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_017",
            (
                f"En {etiqueta_documento(ctx.documento)} hay valor de reteICA "
                f"({formato_importe(ret.valor_ri)}) "
                f"pero no aplica para el tipo de operación "
                f'"{ConceptoCompraChoices(ret.tipo_operacion).label}". '
                "Revise el tercero, el tipo de operación o los valores de retención."
            ),
        )

    # Si hay montos aplicables, el plan debe haber resuelto cuentas (CTBEVT_016).
    if ret.montos and not ret.plan_lineas:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_016",
            (
                f"En {etiqueta_documento(ctx.documento)} no se pudieron resolver "
                "las cuentas de retención. Configure Parámetros → Terceros / ReteICA."
            ),
        )


def generar_lineas_retenciones_desde_contexto(ctx) -> ResultadoRetencionesTerceros:
    """Fase generar — convierte el plan preparado en líneas de asiento."""
    ret = ctx.retenciones
    if ret is None or not ret.aplica or not ret.plan_lineas:
        return ResultadoRetencionesTerceros(lineas=[], total_retenciones=Decimal("0"))

    lineas: list[LineaAsientoPropuesta] = []
    for plan in ret.plan_lineas:
        lineas.append(
            LineaAsientoPropuesta(
                cuenta_contable_id=int(plan.cuenta_id),
                valor_movimiento=plan.valor,
                debito_credito=ret.naturaleza,
                tercero_id=ctx.tercero_id,
                observaciones=_observaciones_retencion(
                    plan.clave,
                    int(ret.tipo_operacion or 0),
                    ret.es_declarante,
                    cuenta_empresa=(plan.origen == ORIGEN_EMPRESA),
                ),
                regla_motor=_regla_motor_retencion_plan(
                    plan,
                    tipo_operacion=int(ret.tipo_operacion or 0),
                    es_declarante=ret.es_declarante,
                ),
                tarifa_origen=_q6(plan.tarifa),
                valor_tarifa_origen=_q6(plan.valor_tarifa or plan.valor),
                base_tarifa_origen=_q6(plan.base),
            )
        )
    return ResultadoRetencionesTerceros(lineas=lineas, total_retenciones=ret.total)


def _grupo_dominante_desde_items(items: list[DocumentoItem]) -> int:
    totales: dict[int, Decimal] = {}
    for item in items:
        grupo_id = item.producto.grupo_id if item.producto else None
        if grupo_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_008",
                (
                    f"El producto de la {etiqueta_producto_item(item)} no tiene grupo de producto. "
                    "Asígnelo en Inventario → Productos."
                ),
            )
        totales[grupo_id] = totales.get(grupo_id, Decimal("0")) + Decimal(
            item.tot_gran_total or 0
        )
    if not totales:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_005",
            "El documento no tiene ítems para contabilizar.",
        )
    return max(totales, key=totales.get)


def _tipo_inventario_dominante_desde_items(items: list[DocumentoItem]) -> int:
    totales: dict[int, Decimal] = {}
    for item in items:
        tipo_id = item.producto.tipo_inventario_id if item.producto else None
        if tipo_id is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_008",
                (
                    f"El producto de la {etiqueta_producto_item(item)} no tiene tipo de inventario. "
                    "Asígnelo en Inventario → Productos."
                ),
            )
        totales[tipo_id] = totales.get(tipo_id, Decimal("0")) + Decimal(
            item.tot_gran_total or 0
        )
    if not totales:
        raise ContabilizarDocumentoReglaError(
            "CTBEVT_005",
            "El documento no tiene ítems para contabilizar.",
        )
    return max(totales, key=totales.get)


def generar_lineas_terceros_retenciones(
    documento: Documento,
    items_qs: QuerySet[DocumentoItem],
) -> ResultadoRetencionesTerceros:
    """Compatibilidad tests — usa fases preparar/validar/generar."""
    from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
        naturaleza_movimiento_por_clase,
    )
    from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (
        ContextoMotorInventario,
    )

    from ewoa.contabilidad.services.motor_reglas_contables.movimiento_inventario_contable import (
        clase_parametrizacion_tipo_inventario,
        documento_movimiento_solo_inventario,
    )

    items = list(items_qs)
    tipo = documento.tipo_de_documento
    clase = int(tipo.clase_documento)
    mov_solo_inv = documento_movimiento_solo_inventario(documento)
    ctx = ContextoMotorInventario(
        documento=documento,
        items=items,
        clase_documento=clase,
        clase_cuenta_ti=clase_parametrizacion_tipo_inventario(tipo),
        tercero_id=documento.tercero_id,
        total_documento=Decimal(documento.tot_gran_total or 0),
        naturaleza_fp=naturaleza_movimiento_por_clase(clase) or "",
        movimiento_solo_inventario=mov_solo_inv,
    )
    ctx.retenciones = preparar_retenciones(ctx)
    validar_retenciones(ctx)
    return generar_lineas_retenciones_desde_contexto(ctx)


def reducir_lineas_por_monto(
    lineas: list[LineaAsientoPropuesta],
    monto: Decimal,
    *,
    codigo_error: str = "CTBEVT_018",
    mensaje_error: str = "El monto a descontar supera el valor de las líneas.",
) -> list[LineaAsientoPropuesta]:
    """Reduce proporcionalmente el valor de cada línea hasta ``monto``."""
    if monto <= 0:
        return lineas
    if not lineas:
        raise ContabilizarDocumentoReglaError(codigo_error, mensaje_error)

    total = sum(linea.valor_movimiento for linea in lineas)
    if total - monto <= Decimal("0"):
        raise ContabilizarDocumentoReglaError(codigo_error, mensaje_error)

    restante_ajuste = monto
    ajustadas: list[LineaAsientoPropuesta] = []
    for indice, linea in enumerate(lineas):
        if restante_ajuste <= 0:
            ajustadas.append(linea)
            continue
        if indice == len(lineas) - 1:
            nuevo_valor = linea.valor_movimiento - restante_ajuste
        else:
            proporcion = linea.valor_movimiento / total
            descuento = (monto * proporcion).quantize(Decimal("0.01"))
            nuevo_valor = linea.valor_movimiento - descuento
            restante_ajuste -= descuento

        if nuevo_valor <= 0:
            continue
        ajustadas.append(
            replace(
                linea,
                valor_movimiento=nuevo_valor,
            )
        )

    if not ajustadas:
        raise ContabilizarDocumentoReglaError(codigo_error, mensaje_error)
    return ajustadas


def ajustar_lineas_forma_pago_por_retenciones(
    lineas_fp: list[LineaAsientoPropuesta],
    monto_retenciones: Decimal,
) -> list[LineaAsientoPropuesta]:
    """Reduce forma de pago en el total retenido (neto a pagar/cobrar)."""
    return reducir_lineas_por_monto(
        lineas_fp,
        monto_retenciones,
        mensaje_error=(
            "El total de forma de pago no cubre las retenciones del documento."
        ),
    )
