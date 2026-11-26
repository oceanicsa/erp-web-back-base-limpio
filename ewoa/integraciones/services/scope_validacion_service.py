"""
Validación de scopes en credenciales.
"""

from __future__ import annotations

from ewoa.integraciones.constants import SCOPE_TODOS
from ewoa.integraciones.errors.errores_integracion import IntegracionValidacionError


def validar_scopes_string(scopes: str) -> str:
    texto = (scopes or "").strip()
    if not texto:
        raise IntegracionValidacionError("scopes no puede estar vacío")
    partes = texto.split()
    invalidas = [p for p in partes if p not in SCOPE_TODOS]
    if invalidas:
        raise IntegracionValidacionError(f"Scopes no válidos: {', '.join(invalidas)}")
    return texto
