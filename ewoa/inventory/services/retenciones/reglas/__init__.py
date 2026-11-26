# -*- coding: utf-8 -*-
"""
Reglas Strategy de retención (mapa Declarante/NoDeclarante × FC/FV + ICA).

Códigos registrados (una sola ``rf.*`` y una ``ri.*`` por corrida)::

    rf.declarante.fc / rf.no_declarante.fc   — factura compra / doc soporte
    rf.declarante.fv / rf.no_declarante.fv   — factura venta (mapa: retenciones
        configuradas por grupo si base mínima; empresa natural no aplica)
    ri.municipal                             — ReteICA (FC/DS, natural no declarante)

Cada regla implementa ``aplica`` → ``calcular`` → ``motivo_no_aplica``.
RF delega en ``calculador_retefuente``; ICA usa ``resolver_valor_por_1000_ica``
(fórmula ``base × valor_por_1000 / 1000``).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from ewoa.contabilidad.models.config_rete_ica import TipoConfigReteIca
from ewoa.contabilidad.services.resolver_pct_ica import resolver_valor_por_1000_ica
from ewoa.inventory.services.retenciones.calculador_retefuente import (
    resultado_rf_desde_calculo,
)
from ewoa.inventory.services.retenciones.constants import DOS_DECIMALES
from ewoa.inventory.services.retenciones.contratos import (
    CalidadTercero,
    ClaseOperacion,
    ContextoRetencion,
    ResultadoRetencion,
)
from ewoa.inventory.services.retenciones.gates import (
    bloqueo_regimen_simple,
    empresa_es_agente_retenedor,
    empresa_es_juridica,
    empresa_es_natural,
    empresa_exenta_retencion,
    misma_ciudad_empresa_tercero,
    tercero_es_persona_natural,
)
from ewoa.inventory.services.retenciones.registro_reglas import registrar_regla

_DOS = DOS_DECIMALES


class ReglaRetencionBase:
    """Contrato mínimo de una regla Strategy (código + aplica/calcular)."""

    codigo: str = "base"
    descripcion: str = ""

    def aplica(self, contexto: ContextoRetencion) -> bool:
        raise NotImplementedError

    def calcular(self, contexto: ContextoRetencion) -> ResultadoRetencion:
        raise NotImplementedError

    def motivo_no_aplica(self, contexto: ContextoRetencion) -> str:
        return f"{self.codigo}: no aplica para este contexto"


def _gate_regimen_simple(contexto: ContextoRetencion, codigo: str) -> str | None:
    if bloqueo_regimen_simple(contexto):
        return f"{codigo}: régimen simple (empresa o tercero) — no aplica"
    return None


def _gates_compra_comunes(contexto: ContextoRetencion, codigo: str) -> str | None:
    msg = _gate_regimen_simple(contexto, codigo)
    if msg:
        return msg
    if not empresa_es_agente_retenedor(contexto):
        return f"{codigo}: empresa no es agente retenedor"
    if contexto.empresa_config.tipo_persona and not empresa_es_juridica(contexto):
        return f"{codigo}: empresa no es jurídica (fase 1 FC)"
    return None


def _gates_venta_comunes(contexto: ContextoRetencion, codigo: str) -> str | None:
    msg = _gate_regimen_simple(contexto, codigo)
    if msg:
        return msg
    if empresa_exenta_retencion(contexto):
        return f"{codigo}: empresa exenta de retención"
    return None


class ReglaReteFuenteDeclaranteFC(ReglaRetencionBase):
    codigo = "rf.declarante.fc"
    descripcion = "ReteFuente — Declarante en Factura de Compra / Doc Soporte"

    def aplica(self, contexto: ContextoRetencion) -> bool:
        if contexto.clase_operacion not in (
            ClaseOperacion.FACTURA_COMPRA,
            ClaseOperacion.DOC_SOPORTE,
        ):
            return False
        if _gates_compra_comunes(contexto, self.codigo):
            return False
        if contexto.calidad_tercero is None:
            return False
        if contexto.calidad_tercero.autorretenedor_en_compra:
            return False
        return contexto.calidad_tercero.calidad == CalidadTercero.DECLARANTE

    def motivo_no_aplica(self, contexto: ContextoRetencion) -> str:
        if contexto.clase_operacion not in (
            ClaseOperacion.FACTURA_COMPRA,
            ClaseOperacion.DOC_SOPORTE,
        ):
            return f"{self.codigo}: clase operación no es FC/DS"
        msg = _gates_compra_comunes(contexto, self.codigo)
        if msg:
            return msg
        if contexto.calidad_tercero is None:
            return f"{self.codigo}: documento sin tercero"
        if contexto.calidad_tercero.autorretenedor_en_compra:
            return f"{self.codigo}: tercero autorretenedor en compra"
        if contexto.calidad_tercero.calidad != CalidadTercero.DECLARANTE:
            return f"{self.codigo}: tercero no es declarante"
        return f"{self.codigo}: no aplica"

    def calcular(self, contexto: ContextoRetencion) -> ResultadoRetencion:
        return resultado_rf_desde_calculo(
            contexto, codigo_regla=self.codigo, alcance="Declarante-FC/DS"
        )


class ReglaReteFuenteNoDeclaranteFC(ReglaRetencionBase):
    codigo = "rf.no_declarante.fc"
    descripcion = "ReteFuente — No declarante en Factura de Compra / Doc Soporte"

    def aplica(self, contexto: ContextoRetencion) -> bool:
        if contexto.clase_operacion not in (
            ClaseOperacion.FACTURA_COMPRA,
            ClaseOperacion.DOC_SOPORTE,
        ):
            return False
        if _gates_compra_comunes(contexto, self.codigo):
            return False
        if contexto.calidad_tercero is None:
            return False
        if contexto.calidad_tercero.autorretenedor_en_compra:
            return False
        return contexto.calidad_tercero.calidad == CalidadTercero.NO_DECLARANTE

    def motivo_no_aplica(self, contexto: ContextoRetencion) -> str:
        if contexto.clase_operacion not in (
            ClaseOperacion.FACTURA_COMPRA,
            ClaseOperacion.DOC_SOPORTE,
        ):
            return f"{self.codigo}: clase operación no es FC/DS"
        msg = _gates_compra_comunes(contexto, self.codigo)
        if msg:
            return msg
        if contexto.calidad_tercero is None:
            return f"{self.codigo}: documento sin tercero"
        if contexto.calidad_tercero.autorretenedor_en_compra:
            return f"{self.codigo}: tercero autorretenedor en compra"
        if contexto.calidad_tercero.calidad != CalidadTercero.NO_DECLARANTE:
            return (
                f"{self.codigo}: tercero es declarante (no aplica rama no declarante)"
            )
        return f"{self.codigo}: no aplica"

    def calcular(self, contexto: ContextoRetencion) -> ResultadoRetencion:
        return resultado_rf_desde_calculo(
            contexto, codigo_regla=self.codigo, alcance="NoDeclarante-FC/DS"
        )


class ReglaReteFuenteDeclaranteFV(ReglaRetencionBase):
    codigo = "rf.declarante.fv"
    descripcion = (
        "ReteFuente — Declarante en Factura de Venta (retenciones configuradas)"
    )

    def aplica(self, contexto: ContextoRetencion) -> bool:
        if contexto.clase_operacion != ClaseOperacion.FACTURA_VENTA:
            return False
        if _gates_venta_comunes(contexto, self.codigo):
            return False
        if empresa_es_natural(contexto):
            return False
        if contexto.calidad_tercero is None:
            return False
        return contexto.calidad_tercero.calidad == CalidadTercero.DECLARANTE

    def motivo_no_aplica(self, contexto: ContextoRetencion) -> str:
        if contexto.clase_operacion != ClaseOperacion.FACTURA_VENTA:
            return f"{self.codigo}: clase operación no es FV"
        msg = _gates_venta_comunes(contexto, self.codigo)
        if msg:
            return msg
        if empresa_es_natural(contexto):
            return f"{self.codigo}: empresa natural — no aplica"
        if contexto.calidad_tercero is None:
            return f"{self.codigo}: documento sin tercero"
        if contexto.calidad_tercero.calidad != CalidadTercero.DECLARANTE:
            return f"{self.codigo}: tercero no es declarante"
        return f"{self.codigo}: no aplica"

    def calcular(self, contexto: ContextoRetencion) -> ResultadoRetencion:
        return resultado_rf_desde_calculo(
            contexto, codigo_regla=self.codigo, alcance="Declarante-FV"
        )


class ReglaReteFuenteNoDeclaranteFV(ReglaRetencionBase):
    codigo = "rf.no_declarante.fv"
    descripcion = (
        "ReteFuente — No declarante en Factura de Venta (retenciones configuradas)"
    )

    def aplica(self, contexto: ContextoRetencion) -> bool:
        if contexto.clase_operacion != ClaseOperacion.FACTURA_VENTA:
            return False
        if _gates_venta_comunes(contexto, self.codigo):
            return False
        if empresa_es_natural(contexto):
            return False
        if contexto.calidad_tercero is None:
            return False
        return contexto.calidad_tercero.calidad == CalidadTercero.NO_DECLARANTE

    def motivo_no_aplica(self, contexto: ContextoRetencion) -> str:
        if contexto.clase_operacion != ClaseOperacion.FACTURA_VENTA:
            return f"{self.codigo}: clase operación no es FV"
        msg = _gates_venta_comunes(contexto, self.codigo)
        if msg:
            return msg
        if empresa_es_natural(contexto):
            return f"{self.codigo}: empresa natural — no aplica"
        if contexto.calidad_tercero is None:
            return f"{self.codigo}: documento sin tercero"
        if contexto.calidad_tercero.calidad != CalidadTercero.NO_DECLARANTE:
            return f"{self.codigo}: tercero es declarante"
        return f"{self.codigo}: no aplica"

    def calcular(self, contexto: ContextoRetencion) -> ResultadoRetencion:
        return resultado_rf_desde_calculo(
            contexto, codigo_regla=self.codigo, alcance="NoDeclarante-FV"
        )


class ReglaReteICA(ReglaRetencionBase):
    """
    ReteICA (mapa + spec §4): FC/DS, natural no declarante, misma ciudad,
    solo si hubo ReteFuente; fórmula base × valor_por_1000 / 1000.
    """

    codigo = "ri.municipal"
    descripcion = "ReteICA — municipal (FC/DS, natural no declarante)"

    def aplica(self, contexto: ContextoRetencion) -> bool:
        if contexto.clase_operacion not in (
            ClaseOperacion.FACTURA_COMPRA,
            ClaseOperacion.DOC_SOPORTE,
        ):
            return False
        if bloqueo_regimen_simple(contexto):
            return False
        if contexto.calidad_tercero is None:
            return False
        if contexto.calidad_tercero.calidad != CalidadTercero.NO_DECLARANTE:
            return False
        if not tercero_es_persona_natural(contexto):
            return False
        if not misma_ciudad_empresa_tercero(contexto):
            return False
        return bool(contexto.items) or contexto.base_documento_sin_iva > 0

    def motivo_no_aplica(self, contexto: ContextoRetencion) -> str:
        if contexto.clase_operacion not in (
            ClaseOperacion.FACTURA_COMPRA,
            ClaseOperacion.DOC_SOPORTE,
        ):
            return f"{self.codigo}: ICA solo en FC/DS según mapa"
        msg = _gate_regimen_simple(contexto, self.codigo)
        if msg:
            return msg
        if contexto.calidad_tercero is None:
            return f"{self.codigo}: sin tercero"
        if contexto.calidad_tercero.calidad != CalidadTercero.NO_DECLARANTE:
            return f"{self.codigo}: solo aplica a no declarantes"
        if not tercero_es_persona_natural(contexto):
            return f"{self.codigo}: tercero no es persona natural"
        if not misma_ciudad_empresa_tercero(contexto):
            return f"{self.codigo}: empresa y tercero no están en la misma ciudad"
        if not contexto.items and contexto.base_documento_sin_iva <= 0:
            return f"{self.codigo}: sin ítems ni base para evaluar ICA"
        return f"{self.codigo}: no aplica"

    def calcular(self, contexto: ContextoRetencion) -> ResultadoRetencion:
        from ewoa.contabilidad.models.config_rete_ica import ConfigReteIcaEmpresa

        tot_rf = Decimal(str(contexto.meta.get("tot_rf_acumulado") or 0))
        if tot_rf <= 0:
            base_rf = Decimal(str(contexto.meta.get("base_rf_aplicada") or 0))
            base = base_rf if base_rf > 0 else contexto.base_documento_sin_iva
            return ResultadoRetencion(
                aplico=False,
                motivo=(
                    f"{self.codigo}: no hubo ReteFuente en la corrida "
                    "— no se calcula ReteICA"
                ),
                detalle={
                    "tot_rf_acumulado": str(tot_rf),
                    "base": str(base),
                    "base_rf_aplicada": str(base_rf),
                },
            )

        # Misma base que RF aplicada (solo ítems/gastos parametrizados), no el total doc.
        base_rf = Decimal(str(contexto.meta.get("base_rf_aplicada") or 0))
        base = base_rf if base_rf > 0 else contexto.base_documento_sin_iva
        if base <= 0:
            return ResultadoRetencion(
                aplico=False,
                motivo=f"{self.codigo}: base sin IVA ≤ 0",
                detalle={"base": str(base), "base_rf_aplicada": str(base_rf)},
            )

        empresa_cfg = ConfigReteIcaEmpresa.objects.first()
        monto_min = Decimal(str(getattr(empresa_cfg, "monto_minimo", 0) or 0))
        omitir_minimo = bool(contexto.meta.get("omitir_monto_minimo"))
        if not omitir_minimo and monto_min > 0 and base < monto_min:
            return ResultadoRetencion(
                aplico=False,
                motivo=(f"{self.codigo}: base {base} < monto mínimo ICA {monto_min}"),
                detalle={"base": str(base), "monto_minimo": str(monto_min)},
            )

        valor_por_1000 = resolver_valor_por_1000_ica()
        origen = "empresa_o_default"
        for item in contexto.items:
            if item.origen == "gasto" and item.gasto_id is not None:
                valor_por_1000 = resolver_valor_por_1000_ica(
                    TipoConfigReteIca.GASTO, item.gasto_id
                )
                origen = f"gasto:{item.gasto_id}"
                break
            if item.origen == "producto" and item.tipo_inventario_id is not None:
                valor_por_1000 = resolver_valor_por_1000_ica(
                    TipoConfigReteIca.TIPO_INVENTARIO, item.tipo_inventario_id
                )
                origen = f"tipo_inventario:{item.tipo_inventario_id}"
                break

        valor = (base * valor_por_1000 / Decimal("1000")).quantize(
            _DOS, rounding=ROUND_HALF_UP
        )
        if valor <= 0:
            return ResultadoRetencion(
                aplico=False,
                motivo=f"{self.codigo}: valor ICA calculado es 0",
                detalle={
                    "base": str(base),
                    "valor_por_1000": str(valor_por_1000),
                    "origen": origen,
                },
            )

        return ResultadoRetencion(
            aplico=True,
            motivo=(
                f"{self.codigo}: ReteICA = {valor} "
                f"(base={base}, por_mil={valor_por_1000}, origen={origen})"
            ),
            valor_retefuente=Decimal("0"),
            valor_reteica=valor,
            detalle={
                "base": str(base),
                "base_rf_aplicada": str(base_rf),
                "base_documento": str(contexto.base_documento_sin_iva),
                "valor_por_1000": str(valor_por_1000),
                "monto_minimo": str(monto_min),
                "origen": origen,
                "tot_rf_acumulado": str(tot_rf),
                "ciudad_empresa": contexto.empresa_config.ciudad_id,
                "ciudad_tercero": (
                    contexto.calidad_tercero.ciudad_id
                    if contexto.calidad_tercero
                    else None
                ),
            },
        )


def cargar_reglas_default() -> None:
    """Registra el set Strategy activo (sin if/else en el orquestador)."""
    for regla in (
        ReglaReteFuenteDeclaranteFC(),
        ReglaReteFuenteNoDeclaranteFC(),
        ReglaReteFuenteDeclaranteFV(),
        ReglaReteFuenteNoDeclaranteFV(),
        ReglaReteICA(),
    ):
        registrar_regla(regla)
