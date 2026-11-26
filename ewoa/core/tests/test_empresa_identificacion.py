"""
Etiqueta NIT/CC según tipo de persona de la empresa.
"""

from ewoa.utils.empresa_identificacion import (
    enrich_datos_empresa_impresion,
    etiqueta_identificacion_empresa,
)


def test_etiqueta_juridica_es_nit():
    assert etiqueta_identificacion_empresa("juridica") == "NIT"


def test_etiqueta_natural_es_cc():
    assert etiqueta_identificacion_empresa("natural") == "CC"
    assert etiqueta_identificacion_empresa(None) == "CC"


def test_enrich_datos_empresa_impresion():
    datos = enrich_datos_empresa_impresion({"razon_social": "X", "nit": "1"})
    assert datos["nit_etiqueta"] == "CC"
    assert datos["tipo_persona"] == "natural"
