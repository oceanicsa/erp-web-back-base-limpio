"""Tests de recuperación del corpus de ayuda."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from ewoa.soporte_ia.services.help_corpus_service import (
    _puntuar_articulo,
    _tokens_pregunta,
    recuperar_top_k,
)

_ARTICULO_TERCEROS = {
    "id": "1",
    "slug": "terceros",
    "title": "Terceros",
    "summary": "Clientes, proveedores y contactos comerciales.",
    "how_to_get_there": "Menú principal → Facturación → Acceso rápido → Terceros.",
    "how_to_use": "1. Crea un tercero e indica si es cliente, proveedor o ambos.",
    "faqs": [
        {"q": "¿Puedo importar terceros?", "a": "Sí, mediante Importar datos."},
    ],
    "help_modules": {"slug": "facturacion", "name": "Facturación"},
}

_ARTICULO_PRODUCTOS = {
    "id": "2",
    "slug": "productos",
    "title": "Productos",
    "summary": "Catálogo de productos y servicios.",
    "how_to_get_there": "Facturación → Acceso rápido → Productos.",
    "help_modules": {"slug": "facturacion", "name": "Facturación"},
}


@pytest.mark.parametrize(
    "pregunta,slug_esperado",
    [
        ("como creo un tercero?", "terceros"),
        ("¿Cómo registro un cliente nuevo?", "terceros"),
        ("¿Dónde configuro productos?", "productos"),
    ],
)
def test_recuperar_top_k_local(pregunta: str, slug_esperado: str):
    articulos = [_ARTICULO_TERCEROS, _ARTICULO_PRODUCTOS]
    top = recuperar_top_k(pregunta, articulos, 3)
    assert top
    assert top[0].get("slug") == slug_esperado


def test_tokens_pregunta_expande_tercero():
    tokens = _tokens_pregunta("como creo un tercero")
    assert "terceros" in tokens


def test_tokens_pregunta_texto_pegado_notacredito():
    tokens = _tokens_pregunta("unanotacredito")
    assert "nota-credito-venta" in tokens


def test_puntuar_prioriza_slug():
    tokens = _tokens_pregunta("terceros")
    score_t = _puntuar_articulo(_ARTICULO_TERCEROS, tokens)
    score_p = _puntuar_articulo(_ARTICULO_PRODUCTOS, tokens)
    assert score_t > score_p


@patch("ewoa.soporte_ia.services.help_corpus_service.buscar_articulo_por_slug")
@patch("ewoa.soporte_ia.services.help_corpus_service.buscar_articulos_api")
def test_recuperar_top_k_api_fallback(mock_q, mock_slug):
    mock_q.return_value = []
    mock_slug.return_value = [_ARTICULO_TERCEROS]
    top = recuperar_top_k(
        "como creo un tercero?",
        [_ARTICULO_PRODUCTOS],
        3,
        help_api_base_url="https://ayudas.example",
    )
    assert top
    assert top[0].get("slug") == "terceros"
    mock_slug.assert_called()
