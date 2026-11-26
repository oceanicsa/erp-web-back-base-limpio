"""Constantes — generación información exógena DIAN."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings

NIT_MENOR_CUANTIA = "222222222"
NIT_EXTERIOR = "444444001"

CODIGOS_TIPO_DOC_EXTERIOR = frozenset({"42", "50"})

MODOS_CALCULO_ORDEN = ("I", "D", "C", "DC", "CD")

FORMATOS_IMPLEMENTADOS = frozenset(
    {
        1001,
        1003,
        1004,
        1005,
        1006,
        1007,
        1008,
        1009,
        1010,
        1011,
        1012,
        1647,
        2275,
        2276,
    }
)

# Columnas Excel (1-based)
COL_A = 1
COL_B = 2
COL_C = 3
COL_D = 4
COL_E = 5
COL_F = 6
COL_G = 7
COL_H = 8
COL_I = 9
COL_J = 10
COL_K = 11
COL_L = 12
COL_M = 13
COL_N = 14
COL_O = 15
COL_P = 16
COL_Q = 17
COL_R = 18
COL_S = 19
COL_T = 20
COL_U = 21
COL_V = 22
COL_W = 23
COL_X = 24
COL_AS = 45


# Alias legibles (hoja 1001 y similares con estructura de tercero)
COL_CONCEPTO = COL_A
COL_TIPO_DOC = COL_B
COL_NIT = COL_C
COL_APELLIDO1 = COL_D
COL_APELLIDO2 = COL_E
COL_NOMBRE1 = COL_F
COL_NOMBRE2 = COL_G
COL_RAZON_SOCIAL = COL_H
COL_DIRECCION = COL_I
COL_DPTO = COL_J
COL_MCP = COL_K
COL_PAIS = COL_L
COL_VALOR_BASE = COL_M

# Primera columna de cuantías por formato (1-based).
# Todo lo anterior es identidad del tercero / concepto y no debe pisarse con valores.
PRIMERA_COLUMNA_VALOR_POR_FORMATO: dict[int, int] = {
    1001: COL_M,
    1004: COL_N,
    1005: COL_I,
    1006: COL_I,
    1007: COL_J,
    1010: COL_M,
    1647: COL_K,
    2276: COL_L,
}


def primera_columna_valor(codigo_formato: int) -> int:
    return PRIMERA_COLUMNA_VALOR_POR_FORMATO.get(int(codigo_formato), COL_M)


def ruta_plantilla_exogena() -> Path:
    return (
        Path(settings.ROOT_DIR)
        / "ewoa/contabilidad/templates/exogena/Anexos_dian_2027.xls"
    )
