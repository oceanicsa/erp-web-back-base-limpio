"""
Plantilla JSON para cuerpo POST hacia API externa.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError

_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


def renderizar_plantilla_cuerpo(
    plantilla: dict[str, Any],
    *,
    variables: dict[str, Any],
) -> dict[str, Any]:
    if not plantilla:
        raise IntegracionNegocioError(
            "Falta plantilla_cuerpo cuando formato_cuerpo es plantilla",
            code="INTEGRACION_CONEXION",
        )
    clon = copy.deepcopy(plantilla)
    return _sustituir_en_arbol(clon, variables)


def _sustituir_en_arbol(nodo: Any, variables: dict[str, Any]) -> Any:
    if isinstance(nodo, str):
        return _sustituir_texto(nodo, variables)
    if isinstance(nodo, list):
        return [_sustituir_en_arbol(x, variables) for x in nodo]
    if isinstance(nodo, dict):
        return {k: _sustituir_en_arbol(v, variables) for k, v in nodo.items()}
    return nodo


def _sustituir_texto(texto: str, variables: dict[str, Any]) -> Any:
    if texto.strip() == "{{data}}":
        return variables.get("data")
    match = _PLACEHOLDER.fullmatch(texto.strip())
    if match:
        clave = match.group(1)
        if clave not in variables:
            raise IntegracionNegocioError(
                f"Variable de plantilla desconocida: {clave}",
                code="INTEGRACION_CONEXION",
            )
        return variables[clave]

    def repl(m: re.Match[str]) -> str:
        clave = m.group(1)
        if clave not in variables:
            raise IntegracionNegocioError(
                f"Variable de plantilla desconocida: {clave}",
                code="INTEGRACION_CONEXION",
            )
        val = variables[clave]
        if isinstance(val, (dict, list)):
            return json.dumps(val, ensure_ascii=False)
        return str(val)

    return _PLACEHOLDER.sub(repl, texto)
