"""Estados de interfaz contable compartidos (HU-CTB-002)."""

from __future__ import annotations

# Valores alineados en inventario, CxC y CxP.
SIN_INTERFAZAR = 0
INTERFAZADO = 1
PENDIENTE_CONTABILIDAD = 2
EN_PROCESO = 5

# Estados desde los que se puede volver a encolar tras corregir parametrización/datos.
ESTADOS_REENCOLABLES_CONTABILIDAD = frozenset({SIN_INTERFAZAR, PENDIENTE_CONTABILIDAD})
