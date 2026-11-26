# -*- coding: utf-8 -*-
"""
Cálculo compartido de ReteFuente.

- Productos: agrupa por ``grupo`` y toma concepto/tarifas de
  ``TipoInventarioRetencionCuentaContable`` (DS reutiliza param FC).
- Gastos (FC): una línea por gasto vía ``GastoRetencionCuentaContable``.
- UVT / base mínima: ``calculador_base`` + concepto de retención.
- Las reglas Strategy llaman aquí y envuelven el resultado en
  ``ResultadoRetencion`` vía ``resultado_rf_desde_calculo``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Optional

from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.services.resolver_tarifa_concepto import (
    resolver_tarifa_por_concepto,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.retenciones.constants import DOS_DECIMALES
from ewoa.inventory.services.retenciones.contratos import (
    CalidadTercero,
    ClaseOperacion,
    ContextoRetencion,
    ResultadoRetencion,
    TipoItemRetencion,
)

_DOS_DECIMALES = DOS_DECIMALES


def _q2(valor: Decimal) -> Decimal:
    return Decimal(valor).quantize(_DOS_DECIMALES, rounding=ROUND_HALF_UP)


def clase_documento_param_retencion(contexto: ContextoRetencion) -> Optional[int]:
    """
    Clase usada en parametrización por grupo (FV/FC).
    Doc soporte reutiliza la param de factura de compra.
    """
    if contexto.clase_operacion == ClaseOperacion.FACTURA_VENTA:
        return TipoDocumentoConstants.CLASE_FACTURA_VENTA
    if contexto.clase_operacion in (
        ClaseOperacion.FACTURA_COMPRA,
        ClaseOperacion.DOC_SOPORTE,
    ):
        return TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    return None


def calidad_tarifa(contexto: ContextoRetencion) -> str:
    """Clave de tarifa del concepto: ``declarante`` | ``no_declarante``."""
    if (
        contexto.calidad_tercero
        and contexto.calidad_tercero.calidad == CalidadTercero.DECLARANTE
    ):
        return "declarante"
    return "no_declarante"


@dataclass
class LineaCalculoRF:
    origen: str
    referencia_id: Optional[int]
    concepto_id: Optional[int]
    concepto_desc: str
    base: Decimal
    pct: Optional[Decimal]
    base_minima: Optional[Decimal]
    valor: Decimal
    omitido_motivo: Optional[str] = None
    grupo_id: Optional[int] = None
    gasto_id: Optional[int] = None


@dataclass
class ResultadoCalculoRF:
    total: Decimal = Decimal("0")
    lineas: list[LineaCalculoRF] = field(default_factory=list)
    bloqueos: list[str] = field(default_factory=list)

    @property
    def hubo_calculo(self) -> bool:
        return self.total > 0 or any(
            l.omitido_motivo is None and l.valor == 0 and l.pct is not None
            for l in self.lineas
        )


def _evaluar_concepto(
    *,
    concepto: ConceptoRetencion,
    base: Decimal,
    calidad: str,
    origen: str,
    referencia_id: Optional[int],
    grupo_id: Optional[int] = None,
    gasto_id: Optional[int] = None,
    omitir_monto_minimo: bool = False,
) -> LineaCalculoRF:
    pct = resolver_tarifa_por_concepto(concepto.pk, calidad)  # type: ignore[arg-type]
    if pct is None:
        return LineaCalculoRF(
            origen=origen,
            referencia_id=referencia_id,
            concepto_id=concepto.pk,
            concepto_desc=concepto.concepto,
            base=base,
            pct=None,
            base_minima=None,
            valor=Decimal("0"),
            omitido_motivo="sin tarifa en concepto",
            grupo_id=grupo_id,
            gasto_id=gasto_id,
        )

    base_min = concepto.base_minima_pesos()
    if base_min is None:
        return LineaCalculoRF(
            origen=origen,
            referencia_id=referencia_id,
            concepto_id=concepto.pk,
            concepto_desc=concepto.concepto,
            base=base,
            pct=pct,
            base_minima=None,
            valor=Decimal("0"),
            omitido_motivo=f"sin UVT para el año {concepto.anio}",
            grupo_id=grupo_id,
            gasto_id=gasto_id,
        )

    if not omitir_monto_minimo and base < base_min:
        return LineaCalculoRF(
            origen=origen,
            referencia_id=referencia_id,
            concepto_id=concepto.pk,
            concepto_desc=concepto.concepto,
            base=base,
            pct=pct,
            base_minima=base_min,
            valor=Decimal("0"),
            omitido_motivo=(
                f"base {base} < mínima {base_min} " f"({concepto.valor_base_uvt} UVT)"
            ),
            grupo_id=grupo_id,
            gasto_id=gasto_id,
        )

    valor = _q2(base * pct / Decimal("100"))
    return LineaCalculoRF(
        origen=origen,
        referencia_id=referencia_id,
        concepto_id=concepto.pk,
        concepto_desc=concepto.concepto,
        base=base,
        pct=pct,
        base_minima=base_min,
        valor=valor,
        omitido_motivo=None,
        grupo_id=grupo_id,
        gasto_id=gasto_id,
    )


def calcular_retefuente_items(contexto: ContextoRetencion) -> ResultadoCalculoRF:
    """
    Productos/servicios → param por grupo + clase doc (base agregada por grupo).
    Gastos → param individual.
    AF u otros sin param → omitidos (no rompen).
    Base siempre sin IVA ni impuestos especiales (INC, IBUA, etc.).
    """
    out = ResultadoCalculoRF()
    clase_param = clase_documento_param_retencion(contexto)
    if clase_param is None:
        out.bloqueos.append("clase de documento sin parametrización RF")
        return out

    calidad = calidad_tarifa(contexto)
    anio = contexto.anio_documento
    omitir_minimo = bool(contexto.meta.get("omitir_monto_minimo"))

    # Cache params grupo → concepto del año
    grupo_ids = {
        i.grupo_id
        for i in contexto.items
        if i.origen == "producto" and i.grupo_id is not None
    }
    params_grupo: dict[int, TipoInventarioRetencionCuentaContable] = {}
    if grupo_ids:
        for row in (
            TipoInventarioRetencionCuentaContable.objects.filter(
                grupo_id__in=grupo_ids,
                clase_documento=clase_param,
            )
            .select_related("concepto_retencion")
            .all()
        ):
            params_grupo[row.grupo_id] = row

    gasto_ids = {
        i.gasto_id
        for i in contexto.items
        if i.origen == "gasto" and i.gasto_id is not None
    }
    params_gasto: dict[int, GastoRetencionCuentaContable] = {}
    if gasto_ids:
        for row in (
            GastoRetencionCuentaContable.objects.filter(gasto_id__in=gasto_ids)
            .select_related("concepto_retencion")
            .all()
        ):
            params_gasto[row.gasto_id] = row

    # Productos: agregar base por grupo antes del UVT mínimo / tarifa.
    bases_por_grupo: dict[int, Decimal] = {}
    ref_por_grupo: dict[int, Optional[int]] = {}
    for item in contexto.items:
        if item.origen != "producto":
            continue
        if item.tipo_item == TipoItemRetencion.ACTIVO_FIJO:
            continue
        base = Decimal(str(item.base_sin_iva or 0))
        if base <= 0:
            continue
        if item.grupo_id is None:
            out.lineas.append(
                LineaCalculoRF(
                    origen="producto",
                    referencia_id=item.referencia_id,
                    concepto_id=None,
                    concepto_desc="",
                    base=base,
                    pct=None,
                    base_minima=None,
                    valor=Decimal("0"),
                    omitido_motivo="producto sin grupo",
                )
            )
            continue
        gid = item.grupo_id
        bases_por_grupo[gid] = bases_por_grupo.get(gid, Decimal("0")) + base
        if gid not in ref_por_grupo:
            ref_por_grupo[gid] = item.referencia_id

    for grupo_id, base in bases_por_grupo.items():
        param = params_grupo.get(grupo_id)
        if param is None or param.concepto_retencion_id is None:
            out.lineas.append(
                LineaCalculoRF(
                    origen="producto",
                    referencia_id=ref_por_grupo.get(grupo_id),
                    concepto_id=None,
                    concepto_desc="",
                    base=base,
                    pct=None,
                    base_minima=None,
                    valor=Decimal("0"),
                    omitido_motivo=(
                        f"sin param RF grupo={grupo_id} " f"clase={clase_param}"
                    ),
                    grupo_id=grupo_id,
                )
            )
            continue
        concepto = param.concepto_retencion
        if concepto is None or concepto.anio != anio:
            concepto = (
                ConceptoRetencion.objects.filter(
                    concepto=getattr(concepto, "concepto", None) or "",
                    anio=anio,
                ).first()
                or concepto
            )
        if concepto is None:
            out.lineas.append(
                LineaCalculoRF(
                    origen="producto",
                    referencia_id=ref_por_grupo.get(grupo_id),
                    concepto_id=None,
                    concepto_desc="",
                    base=base,
                    pct=None,
                    base_minima=None,
                    valor=Decimal("0"),
                    omitido_motivo="concepto de retención no encontrado",
                    grupo_id=grupo_id,
                )
            )
            continue
        linea = _evaluar_concepto(
            concepto=concepto,
            base=base,
            calidad=calidad,
            origen="producto",
            referencia_id=ref_por_grupo.get(grupo_id),
            grupo_id=grupo_id,
            omitir_monto_minimo=omitir_minimo,
        )
        out.lineas.append(linea)
        out.total += linea.valor

    for item in contexto.items:
        base = Decimal(str(item.base_sin_iva or 0))
        if base <= 0:
            continue

        if item.origen == "producto":
            continue

        if item.origen == "gasto":
            if item.gasto_id is None:
                out.lineas.append(
                    LineaCalculoRF(
                        origen="gasto",
                        referencia_id=item.referencia_id,
                        concepto_id=None,
                        concepto_desc="",
                        base=base,
                        pct=None,
                        base_minima=None,
                        valor=Decimal("0"),
                        omitido_motivo="gasto sin id de catálogo",
                    )
                )
                continue
            param = params_gasto.get(item.gasto_id)
            if param is None:
                out.lineas.append(
                    LineaCalculoRF(
                        origen="gasto",
                        referencia_id=item.referencia_id,
                        concepto_id=None,
                        concepto_desc="",
                        base=base,
                        pct=None,
                        base_minima=None,
                        valor=Decimal("0"),
                        omitido_motivo=(
                            f"gasto {item.gasto_id} sin param individual RF"
                        ),
                        gasto_id=item.gasto_id,
                    )
                )
                continue
            concepto = param.concepto_retencion
            if concepto is not None and concepto.anio != anio:
                concepto = (
                    ConceptoRetencion.objects.filter(
                        concepto=concepto.concepto, anio=anio
                    ).first()
                    or concepto
                )
            linea = _evaluar_concepto(
                concepto=concepto,
                base=base,
                calidad=calidad,
                origen="gasto",
                referencia_id=item.referencia_id,
                gasto_id=item.gasto_id,
                omitir_monto_minimo=omitir_minimo,
            )
            out.lineas.append(linea)
            out.total += linea.valor
            continue

        # activo_fijo / desconocido: sin param automática
        out.lineas.append(
            LineaCalculoRF(
                origen=item.origen,
                referencia_id=item.referencia_id,
                concepto_id=None,
                concepto_desc="",
                base=base,
                pct=None,
                base_minima=None,
                valor=Decimal("0"),
                omitido_motivo=f"origen {item.origen} sin param RF automática",
            )
        )

    out.total = _q2(out.total)
    return out


def resultado_rf_desde_calculo(
    contexto: ContextoRetencion,
    *,
    codigo_regla: str,
    alcance: str,
) -> ResultadoRetencion:
    """
    Puente regla → calculador: ejecuta RF y empaqueta ``ResultadoRetencion``
    con detalle de líneas (grupo/gasto, %, base, valor) para logs y
    ``inm_documento_impuesto``.
    """
    calc = calcular_retefuente_items(contexto)
    detalle: dict[str, Any] = {
        "alcance": alcance,
        "anio_documento": contexto.anio_documento,
        "calidad": calidad_tarifa(contexto),
        "lineas": [
            {
                "origen": l.origen,
                "referencia_id": l.referencia_id,
                "grupo_id": l.grupo_id,
                "gasto_id": l.gasto_id,
                "concepto_id": l.concepto_id,
                "concepto": l.concepto_desc,
                "base": str(l.base),
                "pct": str(l.pct) if l.pct is not None else None,
                "base_minima": (
                    str(l.base_minima) if l.base_minima is not None else None
                ),
                "valor": str(l.valor),
                "omitido": l.omitido_motivo,
            }
            for l in calc.lineas
        ],
        "bloqueos": calc.bloqueos,
    }

    if calc.total > 0:
        return ResultadoRetencion(
            aplico=True,
            motivo=(
                f"{codigo_regla}: RF {alcance} = {calc.total} "
                f"({sum(1 for l in calc.lineas if l.omitido_motivo is None)} línea(s))"
            ),
            valor_retefuente=calc.total,
            valor_reteica=Decimal("0"),
            detalle=detalle,
        )

    if not calc.lineas and not calc.bloqueos:
        return ResultadoRetencion(
            aplico=False,
            motivo=f"{codigo_regla}: sin ítems con base para calcular RF ({alcance})",
            detalle=detalle,
        )

    motivos_omit = [l.omitido_motivo for l in calc.lineas if l.omitido_motivo]
    resumen = "; ".join(motivos_omit[:5]) if motivos_omit else "; ".join(calc.bloqueos)
    return ResultadoRetencion(
        aplico=False,
        motivo=f"{codigo_regla}: no se calculó RF ({alcance}): {resumen}",
        detalle=detalle,
    )
