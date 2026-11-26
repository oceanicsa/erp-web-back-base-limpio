"""
Constantes — importación de saldos iniciales de inventario (SINV).
"""

from typing import Dict

OBSERVACION_SALDO_INICIAL = "Saldo inicial — Importación"
OBSERVACION_AJUSTE_SALDOS = "Ajuste por importación de saldos"

MODO_PRIMERA_CARGA = "primera_carga"
MODO_REEMPLAZAR = "reemplazar"
MODO_AGREGAR_AJUSTE = "agregar_ajuste"
MODOS_VALIDOS = frozenset({MODO_PRIMERA_CARGA, MODO_REEMPLAZAR, MODO_AGREGAR_AJUSTE})

TIPO_ERR_NO_ENCONTRADO = "Producto no encontrado"
TIPO_ERR_NO_EXISTENCIAS = "Producto no maneja existencias"
TIPO_ERR_CANTIDAD_COSTO = "Cantidad o costo no válido"
TIPO_ERR_REPETIDO = "Producto repetido"
TIPO_ERR_DESCRIPCION_AMBIGUA = "Descripción ambigua"

AYUDA_POR_TIPO_ERROR: Dict[str, str] = {
    TIPO_ERR_NO_ENCONTRADO: (
        "Cree el producto o corrija la descripción en el archivo."
    ),
    TIPO_ERR_DESCRIPCION_AMBIGUA: (
        "Asigne un nombre distinto a cada producto en el maestro de Productos "
        "y vuelva a importar."
    ),
    TIPO_ERR_NO_EXISTENCIAS: (
        "Active «maneja existencias» en el producto o quite la fila."
    ),
    TIPO_ERR_CANTIDAD_COSTO: (
        "Use números mayores o iguales a cero; cantidad cero no es válida."
    ),
    TIPO_ERR_REPETIDO: "Deje una sola fila por producto.",
}
