"""
Cálculo del dígito de verificación (DV) del NIT según reglas DIAN.
Equivalente al algoritmo del front (códigos 31, 13, 22).
"""

import re

# Códigos DIAN para los que se calcula DV (NIT, cédula, etc.)
CODIGOS_DIAN_CON_DV = ("31", "13", "22")

PESOS_NIT = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)


def calcular_dv_nit(nit_digits: str) -> str:
    """
    Calcula el dígito de verificación para un NIT (solo dígitos).

    Args:
        nit_digits: NIT sin puntos ni guiones, solo números.

    Returns:
        Dígito de verificación como string (0-10). Vacío si nit_digits vacío.
    """
    if not nit_digits or not nit_digits.strip():
        return ""
    nit = nit_digits.strip()
    suma = 0
    for i, peso in enumerate(PESOS_NIT):
        if i >= len(nit):
            break
        d = int(nit[len(nit) - 1 - i], 10)
        suma += d * peso
    r = suma % 11
    dv = (11 - r) if r > 1 else r
    return str(dv)


def nit_para_endpoint_faclatam(
    nit_empresa: str,
    codigo_dian: str | int | None,
) -> str:
    """
    NIT listo para usar en el path del endpoint (ej. config/{nit}/0).
    Solo añade el DV cuando el tipo de documento es 31, 13 o 22 (DIAN).

    Args:
        nit_empresa: NIT de la empresa (puede tener puntos/guiones).
        codigo_dian: Código DIAN del tipo de documento (31, 13, 22, etc.).

    Returns:
        Solo dígitos del NIT, o NIT + DV cuando aplica (ej. 9001234567).
    """
    import re

    nit_digits = re.sub(r"\D", "", str(nit_empresa or "")) or "0"
    codigo = str(codigo_dian).strip() if codigo_dian is not None else ""
    if codigo in CODIGOS_DIAN_CON_DV and nit_digits != "0":
        dv = calcular_dv_nit(nit_digits)
        if dv:
            return nit_digits + dv
    return nit_digits


def _nit_base_sin_dv_apendido(nit_digits: str) -> str:
    """Si el último dígito es DV válido del resto, devuelve la base."""
    if len(nit_digits) < 2 or not nit_digits.isdigit():
        return nit_digits
    base = nit_digits[:-1]
    dv = calcular_dv_nit(base)
    if dv and nit_digits[-1] == dv:
        return base
    return nit_digits


def identificacion_dian_sin_codigo_verificacion(valor: str) -> str:
    """
    NIT / documento adquiriente para QR DIAN (NitFac, DocAdq): solo dígitos base,
    sin DV ni separadores.
    """
    texto = re.sub(r"[.\s]", "", str(valor or "").strip())
    if not texto:
        return ""
    if "-" in texto:
        return re.sub(r"\D", "", texto.split("-", 1)[0])
    solo_digitos = re.sub(r"\D", "", texto)
    if solo_digitos.isdigit() and len(solo_digitos) >= 2:
        return _nit_base_sin_dv_apendido(solo_digitos)
    return solo_digitos or texto
