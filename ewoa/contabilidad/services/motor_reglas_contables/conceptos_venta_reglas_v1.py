"""
Motor de reglas v1 — conceptos de venta (propina, bolsa, domicilio, flete).

La contrapartida de estos valores la cubre la forma de pago (incluye propina en FP).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ewoa.contabilidad.constants.herencia_clase_documento_contable import (
    clase_documento_cuenta_base,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.config_conceptos_venta import ConfigConceptosVentaEmpresa
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
    total_propina_documento,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega_usuario,
    etiqueta_documento,
    formato_importe,
    regla_motor_conceptos_venta,
)
from ewoa.contabilidad.services.motor_reglas_contables.tipo_inventario_reglas_v1 import (
    _naturaleza_base_e_impuestos,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

_CONCEPTOS_ORDEN = (
    ("propina", "Propina"),
    ("bolsa", "Bolsa"),
    ("domicilio", "Domicilio"),
    ("flete", "Flete"),
)

_CAMPO_CUENTA = {
    "propina": "cuenta_propina",
    "bolsa": "cuenta_bolsa",
    "domicilio": "cuenta_domicilio",
    "flete": "cuenta_flete",
}


@dataclass(frozen=True)
class ConceptoVentaResuelto:
    concepto: str
    etiqueta: str
    valor: Decimal
    cuenta: PlanDeCuentas


def _aplica_conceptos_venta(clase_documento: int) -> bool:
    return (
        clase_documento_cuenta_base(int(clase_documento))
        == TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )


def _obtener_config() -> ConfigConceptosVentaEmpresa | None:
    return (
        ConfigConceptosVentaEmpresa.objects.select_related(
            "cuenta_propina",
            "cuenta_bolsa",
            "cuenta_domicilio",
            "cuenta_flete",
        )
        .order_by("id")
        .first()
    )


def _valor_concepto(documento, concepto: str) -> Decimal:
    if concepto == "propina":
        return total_propina_documento(documento)
    if concepto == "bolsa":
        return normalizar_monto_contable(documento.valor_total_bolsas or 0)
    if concepto == "domicilio":
        if not getattr(documento, "domicilio_activo", False):
            return Decimal("0")
        return normalizar_monto_contable(getattr(documento, "domicilio_monto", 0) or 0)
    if concepto == "flete":
        return normalizar_monto_contable(documento.valor_flete or 0)
    return Decimal("0")


def _valores_conceptos(documento) -> list[tuple[str, str, Decimal]]:
    resultado: list[tuple[str, str, Decimal]] = []
    for concepto, etiqueta in _CONCEPTOS_ORDEN:
        valor = _valor_concepto(documento, concepto)
        if valor > 0:
            resultado.append((concepto, etiqueta, valor))
    return resultado


def _mensaje_sin_cuenta_concepto(etiqueta: str, documento) -> str:
    doc = etiqueta_documento(documento)
    return (
        f"El documento {doc} contiene un valor de {etiqueta} que no tiene una "
        "cuenta contable parametrizada. Si deseas contabilizarlo automáticamente, "
        "configura la cuenta correspondiente."
    )


def preparar_conceptos_venta(ctx) -> list[ConceptoVentaResuelto]:
    if ctx.es_modo_gasto or not _aplica_conceptos_venta(ctx.clase_documento):
        return []

    config = _obtener_config()
    documento = ctx.documento
    resueltos: list[ConceptoVentaResuelto] = []

    for concepto, etiqueta, valor in _valores_conceptos(documento):
        campo = _CAMPO_CUENTA[concepto]
        cuenta = getattr(config, campo, None) if config is not None else None
        if cuenta is None:
            raise ContabilizarDocumentoReglaError(
                "CTBEVT_080",
                _mensaje_sin_cuenta_concepto(etiqueta, documento),
            )
        resueltos.append(
            ConceptoVentaResuelto(
                concepto=concepto,
                etiqueta=etiqueta,
                valor=valor,
                cuenta=cuenta,
            )
        )
    return resueltos


def validar_conceptos_venta(ctx) -> None:
    """Fase validación — conceptos de venta con valor deben tener cuenta PUC."""
    preparar_conceptos_venta(ctx)


def generar_lineas_conceptos_venta_desde_contexto(
    ctx,
) -> list[LineaAsientoPropuesta]:
    """Fase generación — una línea por concepto con valor."""
    if ctx.es_modo_gasto or not _aplica_conceptos_venta(ctx.clase_documento):
        return []

    documento = ctx.documento
    naturaleza = _naturaleza_base_e_impuestos(ctx.naturaleza_fp)
    lineas: list[LineaAsientoPropuesta] = []

    for item in ctx.conceptos_venta:
        contexto = (
            f"En {etiqueta_documento(documento)} el concepto {item.etiqueta} "
            f"({formato_importe(item.valor)})"
        )
        centro_costo_id = centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=item.cuenta,
            contexto=contexto,
        )
        lineas.append(
            LineaAsientoPropuesta(
                cuenta_contable_id=item.cuenta.pk,
                valor_movimiento=item.valor,
                debito_credito=naturaleza,
                tercero_id=documento.tercero_id,
                centro_costo_id=centro_costo_id,
                regla_motor=regla_motor_conceptos_venta(concepto=item.concepto),
            )
        )
    return lineas
