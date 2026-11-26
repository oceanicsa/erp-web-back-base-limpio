# -*- coding: utf-8 -*-
"""
Gates transversales del mapa de retenciones (empresa / tercero).

Usados por las reglas Strategy antes de calcular. Convención:
- Flags ``None`` en empresa suelen significar “sin dato” / compat (p. ej. agente
  retenedor → True por defecto en FC).
"""

from __future__ import annotations

from ewoa.common.models.tercero import NaturalezaJuridica
from ewoa.inventory.services.retenciones.contratos import ContextoRetencion


def empresa_es_juridica(contexto: ContextoRetencion) -> bool:
    """True si ``empresa_config.tipo_persona`` es jurídica."""
    tipo = (contexto.empresa_config.tipo_persona or "").lower()
    return tipo == "juridica"


def empresa_es_natural(contexto: ContextoRetencion) -> bool:
    tipo = (contexto.empresa_config.tipo_persona or "").lower()
    return tipo == "natural"


def empresa_es_agente_retenedor(contexto: ContextoRetencion) -> bool:
    """FC: la empresa debe ser agente retenedor. None → True (compat)."""
    flag = contexto.empresa_config.es_agente_retenedor
    if flag is None:
        return True
    return bool(flag)


def empresa_exenta_retencion(contexto: ContextoRetencion) -> bool:
    """FV: si la empresa está exenta, no le practican."""
    return bool(contexto.empresa_config.es_exenta_retencion)


def bloqueo_regimen_simple(contexto: ContextoRetencion) -> bool:
    """
    True = no aplicar retención por régimen simple.
    - Empresa SIMPLE → siempre bloquea.
    - Tercero O-47 → bloquea salvo practicar_retencion_regimen_simple.
    """
    if contexto.empresa_config.es_regimen_simple:
        return True
    if contexto.calidad_tercero and contexto.calidad_tercero.regimen_simple_o47:
        return not bool(contexto.empresa_config.practicar_retencion_regimen_simple)
    return False


def empresa_o_tercero_regimen_simple(contexto: ContextoRetencion) -> bool:
    """Alias histórico: True si hay bloqueo por SIMPLE."""
    return bloqueo_regimen_simple(contexto)


def tercero_es_persona_natural(contexto: ContextoRetencion) -> bool:
    if contexto.calidad_tercero is None:
        return False
    nat = (contexto.calidad_tercero.naturaleza_juridica or "").upper()
    return nat in (NaturalezaJuridica.NATURAL, "N", "NATURAL")


def _norm_codigo_dane_ciudad(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s or None


def misma_ciudad_empresa_tercero(contexto: ContextoRetencion) -> bool:
    emp_dane = _norm_codigo_dane_ciudad(
        getattr(contexto.empresa_config, "ciudad_codigo_dane", None)
    )
    ter_dane = None
    if contexto.calidad_tercero is not None:
        ter_dane = _norm_codigo_dane_ciudad(
            getattr(contexto.calidad_tercero, "ciudad_codigo_dane", None)
        )
    if emp_dane and ter_dane:
        return emp_dane == ter_dane

    emp = contexto.empresa_config.ciudad_id
    ter = (
        contexto.calidad_tercero.ciudad_id
        if contexto.calidad_tercero is not None
        else None
    )
    if emp is None or ter is None:
        return False
    return int(emp) == int(ter)
