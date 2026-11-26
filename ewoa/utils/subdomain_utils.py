"""
Utilidades compartidas para el manejo de subdominios
"""

import re
from typing import Optional


def limpiar_nombre_subdominio(subdominio: str, max_length: int = 63) -> str:
    """
    Limpia el nombre del subdominio para que sea compatible con DNS

    Args:
        subdominio: Nombre del subdominio a limpiar
        max_length: Longitud máxima permitida (por defecto 63 caracteres)

    Returns:
        Nombre del subdominio limpio y compatible con DNS
    """
    if not subdominio:
        return ""

    # Convertir a minúsculas
    subdominio_limpio = subdominio.lower()

    # Solo permitir letras, números y guiones
    subdominio_limpio = re.sub(r"[^a-z0-9-]", "", subdominio_limpio)

    # No puede empezar ni terminar con guión
    subdominio_limpio = subdominio_limpio.strip("-")

    # Limitar longitud
    if len(subdominio_limpio) > max_length:
        subdominio_limpio = subdominio_limpio[:max_length]
        # Asegurar que no termine en guión después del truncamiento
        subdominio_limpio = subdominio_limpio.rstrip("-")

    return subdominio_limpio


def validar_nombre_subdominio(subdominio: str) -> tuple[bool, Optional[str]]:
    """
    Valida si un nombre de subdominio es válido

    Args:
        subdominio: Nombre del subdominio a validar

    Returns:
        Tupla con (es_válido, mensaje_error)
    """
    if not subdominio:
        return False, "El subdominio no puede estar vacío"

    if len(subdominio) > 63:
        return False, "El subdominio no puede tener más de 63 caracteres"

    if not re.match(r"^[a-z0-9-]+$", subdominio):
        return (
            False,
            "El subdominio solo puede contener letras minúsculas, números y guiones",
        )

    if subdominio.startswith("-") or subdominio.endswith("-"):
        return False, "El subdominio no puede empezar ni terminar con guión"

    if subdominio.startswith("xn--"):
        return False, "El subdominio no puede empezar con 'xn--'"

    return True, None


def generar_nombre_subdominio_sugerido(identificacion: str) -> str:
    """
    Genera un nombre de subdominio sugerido basado en la identificación

    Args:
        identificacion: Identificación del suscriptor

    Returns:
        Nombre de subdominio sugerido y limpio
    """
    return limpiar_nombre_subdominio(identificacion)
