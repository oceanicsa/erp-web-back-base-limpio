# -*- coding: utf-8 -*-
"""
Constantes del paquete de retenciones automáticas.

Centraliza literales compartidos (familias de reglas, precisión decimal,
códigos de error de retención manual/reimputación) para que el resto del
código no use strings mágicos.
"""

from __future__ import annotations

from decimal import Decimal

# ---------------------------------------------------------------------------
# Familias Strategy (orquestador)
# ---------------------------------------------------------------------------
# Códigos de regla: ``rf.*`` (retefuente) y ``ri.*`` (reteICA).
# Como máximo una regla de cada familia aplica por corrida.
FAMILIA_RETEFUENTE = "rf"
FAMILIA_RETEICA = "ri"
PREFIJO_REGLA_RETEFUENTE = f"{FAMILIA_RETEFUENTE}."
PREFIJO_REGLA_RETEICA = f"{FAMILIA_RETEICA}."

# ---------------------------------------------------------------------------
# Precisión monetaria
# ---------------------------------------------------------------------------
# Dos decimales: valores de retención mostrados / aplicados en cabecera.
DOS_DECIMALES = Decimal("0.01")
# Seis decimales: bases/% internas y campos Decimal de cabecera.
SEIS_DECIMALES = Decimal("0.000001")

# ---------------------------------------------------------------------------
# Códigos API — retención manual / reimputación (DOCINV_RET_*)
# ---------------------------------------------------------------------------
DOCINV_RET_002 = "DOCINV_RET_002"  # Monto inválido / faltan totales o impuestos
DOCINV_RET_003 = "DOCINV_RET_003"  # Clase documento fuera de alcance (no FV/FC/DS)
DOCINV_RET_004 = "DOCINV_RET_004"  # Abonos de cartera — no editar retención
DOCINV_RET_005 = "DOCINV_RET_005"  # Sin asiento contable para reimputar
DOCINV_RET_006 = "DOCINV_RET_006"  # Falló regenerar retención/FP en el asiento
DOCINV_RET_007 = "DOCINV_RET_007"  # Porcentaje de retención > 100%
DOCINV_RET_008 = "DOCINV_RET_008"  # Base de retención > valor del documento
DOCINV_RET_009 = "DOCINV_RET_009"  # Valor de retención > base de la línea
DOCINV_RET_010 = "DOCINV_RET_010"  # Suma de retenciones > total del documento
