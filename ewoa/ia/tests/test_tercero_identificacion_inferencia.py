"""Tests: inferencia NIT/cédula OceanicIA."""

import pytest

from ewoa.ia.services.tercero_identificacion_inferencia import (
    es_identificacion_tipo_nit,
    extraer_identificacion_de_contexto,
    extraer_nombre_tercero_de_contexto,
    inferir_codigo_dian_identificacion,
    inferir_naturaleza_juridica,
    normalizar_codigo_dian,
    normalizar_mensaje_texto_crear_tercero,
)


@pytest.mark.parametrize(
    ("identificacion", "esperado"),
    [
        ("12345123", "13"),
        ("1088247458", "13"),
        ("900123456", "31"),
        ("901555444", "31"),
        ("812345678", "31"),
        ("912345678", "31"),
    ],
)
def test_inferir_codigo_dian_identificacion(identificacion, esperado):
    assert inferir_codigo_dian_identificacion(identificacion) == esperado


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("31", "31"),
        ("13", "13"),
        ("3", "03"),
        (3, "03"),
    ],
)
def test_normalizar_codigo_dian(valor, esperado):
    assert normalizar_codigo_dian(valor) == esperado


def test_es_identificacion_tipo_nit_prefijos():
    assert es_identificacion_tipo_nit("900123456") is True
    assert es_identificacion_tipo_nit("12345123") is False


def test_inferir_naturaleza_juridica():
    assert inferir_naturaleza_juridica("31") == "J"
    assert inferir_naturaleza_juridica("13") == "N"


def test_extraer_identificacion_de_contexto():
    historial = [
        {"rol": "user", "contenido": "créame el tercero jose uhia"},
        {"rol": "assistant", "contenido": "indica identificación"},
    ]
    assert extraer_identificacion_de_contexto("12345123", historial) == "12345123"
    assert (
        extraer_identificacion_de_contexto(
            "ok", historial + [{"rol": "user", "contenido": "12345123"}]
        )
        == "12345123"
    )


def test_extraer_nombre_tercero_de_contexto():
    historial = [{"contenido": "créame el tercero jose uhia"}]
    assert extraer_nombre_tercero_de_contexto("", historial) == "Jose Uhia"


def test_normalizar_mensaje_texto_crear_tercero():
    largo = (
        "Para preparar el alta de José Uhia necesito su número de identificación, "
        "el tipo de documento (cédula, NIT, pasaporte, etc.) y confirmar si es "
        "persona natural o jurídica."
    )
    historial = [{"contenido": "créame el tercero jose uhia"}]
    assert (
        normalizar_mensaje_texto_crear_tercero(largo, pregunta="", historial=historial)
        == "¿Cuál es la identificación de Jose Uhia?"
    )


def test_normalizar_mensaje_no_toca_confirmacion():
    mensaje = "Preparo el alta de José Uhia para que la confirmes."
    assert normalizar_mensaje_texto_crear_tercero(mensaje) == mensaje
