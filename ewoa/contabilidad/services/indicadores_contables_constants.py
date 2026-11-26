"""
Constantes — dashboard Indicadores contables (HU-IND-001).

Prefijos PUC usados en agregaciones sobre ``cte_saldo_contable``.
Las agregaciones filtran solo cuentas ``tipo_cuenta=DETALLE``.
"""

from __future__ import annotations

# TTL cache Redis/local por bloque (segundos). No es tiempo real: tras
# registrar/reconstruir saldos el tablero puede mostrar cifras hasta este TTL.
CACHE_TTL_INDICADORES = 90

# PyG — movimientos del período (no saldo_anterior / YTD).
PREFIJO_INGRESOS_OPERACIONALES = ("41",)
PREFIJO_OTROS_INGRESOS = ("42",)
PREFIJO_COSTOS_VENTA = ("61", "62", "71")  # HU: según actividad; Fase 1 suma los tres
PREFIJO_GASTOS_OPERACIONALES = ("51", "52", "53")
# Tras utilidad operacional: impuestos y cierre (53 ya va en gastos operacionales → no se resta 2 veces)
PREFIJO_IMPUESTOS_Y_CIERRE = ("54", "59")

# Base renta (utilidad fiscal aproximada HU: grupos 4, 5, 6, 7)
PREFIJO_CLASE_INGRESOS = ("4",)
PREFIJO_CLASE_GASTOS = ("5",)
PREFIJO_CLASE_COSTOS = ("6", "7")

# Balance
PREFIJO_ACTIVOS = ("1",)
PREFIJO_PASIVOS = ("2",)
PREFIJO_PATRIMONIO = ("3",)
PREFIJO_ACTIVO_CORRIENTE = ("11", "12", "13", "14", "15")
PREFIJO_PASIVO_CORRIENTE = ("21", "22", "23", "24")

# Flujo / tesorería — brutos grupo 11 (no flujo operativo contable)
PREFIJO_DISPONIBLE = ("11",)
PREFIJO_BANCOS = ("1110", "1120")  # Cuentas corrientes (1110) + bancos (1120)

# Tributario — PUC Oceanic (fase 1 hardcodeado; parametrizar por tenant en fase 2)
PREFIJO_IVA = ("2408",)
PREFIJO_IVA_GENERADO = ("240805",)
PREFIJO_IVA_DESCONTABLE = ("240810", "240815")
PREFIJO_RETEFUENTE = ("2365",)
PREFIJO_CARTERA = ("13",)
PREFIJO_PROVEEDORES = ("22",)

# Tarifa renta por defecto si no hay parametrización (fase 1).
TARIFA_RENTA_DEFAULT = 0.35
TARIFA_RENTA_ORIGEN = "default"

# Permiso dedicado (no view_plandecuentas; staff genérico no basta).
PERMISO_VER_INDICADORES = "contabilidad.view_indicadorescontables"
PERMISO_CAMBIAR_PROYECCION_CUENTAS = (
    "contabilidad.change_indicadoresproyeccionimpuestocuenta"
)
