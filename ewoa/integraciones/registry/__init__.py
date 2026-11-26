"""
Registro canónico de entidades de la pasarela (metadata v1).
"""

from ewoa.integraciones.registry.entidades import (
    ENTIDADES_ENTRADA,
    ENTIDADES_SALIDA,
    entidad_a_operacion_crear,
    entidad_a_scope_crear,
    entidad_a_scope_leer,
    es_entidad_entrada_valida,
    es_entidad_salida_valida,
)

__all__ = [
    "ENTIDADES_ENTRADA",
    "ENTIDADES_SALIDA",
    "entidad_a_operacion_crear",
    "entidad_a_scope_crear",
    "entidad_a_scope_leer",
    "es_entidad_entrada_valida",
    "es_entidad_salida_valida",
]
