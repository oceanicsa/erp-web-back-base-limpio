"""
Etiqueta visual NIT vs CC según tipo de persona de la empresa.
"""

from typing import Any, Mapping, Optional

from ewoa.core.models.suscriptor import TipoPersonaEmpresaChoices


def etiqueta_identificacion_empresa(tipo_persona: Optional[Any]) -> str:
    """
    Jurídica → ``NIT``; natural u otro → ``CC`` (solo presentación).
    """
    if str(tipo_persona or "").lower() == TipoPersonaEmpresaChoices.JURIDICA:
        return "NIT"
    return "CC"


def nit_etiqueta_desde_datos_empresa(empresa: Mapping[str, Any]) -> str:
    pref = empresa.get("nit_etiqueta")
    if pref:
        return str(pref)
    return etiqueta_identificacion_empresa(empresa.get("tipo_persona"))


def enrich_datos_empresa_impresion(datos: Mapping[str, Any]) -> dict[str, Any]:
    """
    Añade ``tipo_persona`` y ``nit_etiqueta`` al dict de empresa para impresión.
    """
    out = dict(datos)
    tipo = out.get("tipo_persona")
    if tipo is None:
        tipo = TipoPersonaEmpresaChoices.NATURAL
        out["tipo_persona"] = tipo
    out["nit_etiqueta"] = etiqueta_identificacion_empresa(tipo)
    return out
