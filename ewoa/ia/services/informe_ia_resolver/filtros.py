"""Normalización de filtros enviados por el front (camelCase → snake_case)."""

from __future__ import annotations

import re
from typing import Any, Dict


def _camel_a_snake(nombre: str) -> str:
    if "_" in nombre or not nombre:
        return nombre
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", nombre)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def normalizar_claves_filtros(filtros: Dict[str, Any] | None) -> Dict[str, Any]:
    if not filtros:
        return {}
    out: Dict[str, Any] = {}
    for clave, valor in filtros.items():
        if valor is None:
            continue
        out[_camel_a_snake(clave)] = valor
    return out


def aplicar_alias_query(
    params: Dict[str, Any], alias: Dict[str, str]
) -> Dict[str, Any]:
    out = dict(params)
    for origen, destino in alias.items():
        if origen in out and destino not in out:
            out[destino] = out.pop(origen)
    return out


# Claves de UI que el PDF ya traduce al query del informe.
_ALIAS_QUERY_INFORME = {
    "bodega_ids": "bodegas",
    "cuenta_contable_ids": "cuenta_contable",
    "tipo_documento_ids": "tipo_documento",
}


def _aplanar_en(clave: str, valor: Any, out: Dict[str, Any]) -> None:
    if isinstance(valor, dict):
        if "anio" in valor and "mes" in valor:
            anio = valor.get("anio")
            mes = valor.get("mes")
            if anio not in (None, ""):
                out[f"{clave}[anio]"] = anio
            if mes not in (None, ""):
                out[f"{clave}[mes]"] = mes
            return
        for sub, subvalor in valor.items():
            if subvalor is None or subvalor == "":
                continue
            sub_clave = _camel_a_snake(str(sub))
            _aplanar_en(f"{clave}[{sub_clave}]", subvalor, out)
        return
    out[clave] = valor


def preparar_filtros_query(filtros: Dict[str, Any] | None) -> Dict[str, Any]:
    """Snake_case, alias de informe y dicts anidados como ``clave[sub]``."""
    params = aplicar_alias_query(
        normalizar_claves_filtros(filtros),
        _ALIAS_QUERY_INFORME,
    )
    out: Dict[str, Any] = {}
    for clave, valor in params.items():
        if valor is None or valor == "":
            continue
        _aplanar_en(clave, valor, out)
    return out
