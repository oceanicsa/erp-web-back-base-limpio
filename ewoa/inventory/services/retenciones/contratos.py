# -*- coding: utf-8 -*-
"""Contratos del motor de retenciones automáticas (dispatcher)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Optional, Protocol, runtime_checkable


class ClaseOperacion(str, Enum):
    FACTURA_VENTA = "FV"
    FACTURA_COMPRA = "FC"
    DOC_SOPORTE = "DS"
    OTRA = "OTRA"


class CalidadTercero(str, Enum):
    DECLARANTE = "declarante"
    NO_DECLARANTE = "no_declarante"


class TipoItemRetencion(str, Enum):
    PRODUCTO = "producto"
    SERVICIO = "servicio"
    GASTO = "gasto"
    ACTIVO_FIJO = "activo_fijo"
    DESCONOCIDO = "desconocido"


@dataclass(frozen=True)
class ItemContextoRetencion:
    """Ítem relevante para decidir qué reglas evaluar / calcular."""

    origen: str  # producto | gasto | activo_fijo
    tipo_item: TipoItemRetencion
    referencia_id: Optional[int] = None
    concepto_compra: Optional[int] = None
    base_sin_iva: Decimal = Decimal("0")
    descripcion: str = ""
    # Catálogos: RF por grupo; ICA por gasto / tipo inventario.
    gasto_id: Optional[int] = None
    tipo_inventario_id: Optional[int] = None
    grupo_id: Optional[int] = None


@dataclass
class CalidadTerceroDetalle:
    es_declarante: bool
    naturaleza_juridica: str
    autorretenedor_en_compra: bool
    agente_retenedor_en_venta: bool
    regimen_simple_o47: bool
    calidad: CalidadTercero
    ciudad_id: Optional[int] = None
    ciudad_codigo_dane: Optional[str] = None


@dataclass
class EmpresaConfigRetencion:
    """
    Config empresa para gates de retención.

    En esta rama los flags suelen venir en ``None`` (placeholder).
    Reglas productivas: si ``es_agente_retenedor is None`` → no asumir True;
    tratar como “sin dato” / no aplica hasta cablear flags reales.
    """

    es_agente_retenedor: Optional[bool] = None
    es_exenta_retencion: Optional[bool] = None
    es_regimen_simple: Optional[bool] = None
    practicar_retencion_regimen_simple: bool = False
    tipo_persona: Optional[str] = None  # natural | juridica
    ciudad_id: Optional[int] = None
    ciudad_codigo_dane: Optional[str] = None
    extras: dict[str, Any] = field(default_factory=dict)


@dataclass
class ContextoRetencion:
    """
    Contexto de una corrida. ``items`` es tupla (inmutable).
    ``meta`` es dict mutable a propósito para acumulados entre reglas;
    no mutar ``items`` desde una regla.
    """

    documento_id: int
    fecha_documento: date
    anio_documento: int
    clase_documento: int
    clase_operacion: ClaseOperacion
    tercero_id: Optional[int]
    calidad_tercero: Optional[CalidadTerceroDetalle]
    tipo_operacion: Optional[int]
    items: tuple[ItemContextoRetencion, ...]
    empresa_config: EmpresaConfigRetencion
    tot_gran_total: Decimal = Decimal("0")
    tot_valor_iva: Decimal = Decimal("0")
    base_documento_sin_iva: Decimal = Decimal("0")
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class ResultadoRetencion:
    """Salida de una regla. El orquestador agrega; no asienta contabilidad."""

    aplico: bool
    motivo: str
    valor_retefuente: Decimal = Decimal("0")
    valor_reteica: Decimal = Decimal("0")
    detalle: dict[str, Any] = field(default_factory=dict)


@dataclass
class EjecucionOrquestador:
    documento_id: int
    reglas_evaluadas: int
    reglas_aplicadas: int
    tot_valor_retefuente: Decimal
    tot_valor_reteica: Decimal
    motivo_resumen: str
    logs_ids: list[int] = field(default_factory=list)


@runtime_checkable
class IReglaRetencion(Protocol):
    """
    Strategy: cada combinación (Declarante-FC, NoDeclarante-FV, ReteICA, …)
    implementa esta interfaz. El orquestador no conoce la lógica interna.
    """

    codigo: str
    descripcion: str

    def aplica(self, contexto: ContextoRetencion) -> bool:
        """True si esta regla debe calcularse para el contexto."""

    def calcular(self, contexto: ContextoRetencion) -> ResultadoRetencion:
        """Calcula (o explica por qué no hay valor). Solo se llama si aplica()."""

    def motivo_no_aplica(self, contexto: ContextoRetencion) -> str:
        """Motivo trazable cuando aplica() es False."""
