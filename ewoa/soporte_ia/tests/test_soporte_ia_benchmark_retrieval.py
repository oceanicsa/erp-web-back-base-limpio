"""Benchmark de recuperación RAG (sin LLM)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ewoa.soporte_ia.services.help_corpus_service import recuperar_top_k
from ewoa.soporte_ia.services.rutas_catalogo import route_key_desde_slug

_BENCHMARK_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "benchmark_preguntas.json"
)


def _cargar_corpus_benchmark() -> list[dict]:
    """Artículos sintéticos alineados con ayudas públicas (slugs reales)."""
    with _BENCHMARK_PATH.open(encoding="utf-8") as fh:
        items = json.load(fh)
    por_slug: dict[str, dict] = {}
    for item in items:
        for slug in item.get("expected_slugs") or []:
            if slug in por_slug:
                continue
            por_slug[slug] = {
                "id": slug,
                "slug": slug,
                "title": slug.replace("-", " ").title(),
                "summary": f"Ayuda sobre {slug}.",
                "how_to_get_there": f"Menú → módulo → {slug}.",
                "how_to_use": "1. Abre la pantalla. 2. Guarda.",
                "help_modules": {"slug": item.get("modulo", "general")},
            }
    return list(por_slug.values())


def _cargar_benchmark():
    with _BENCHMARK_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


@pytest.mark.parametrize(
    "caso",
    [c for c in _cargar_benchmark() if c.get("expected_slugs")],
    ids=lambda c: c.get("id", "?"),
)
def test_benchmark_recupera_slug_esperado(caso: dict):
    articulos = _cargar_corpus_benchmark()
    top = recuperar_top_k(
        caso["pregunta"],
        articulos,
        6,
        help_api_base_url="",
    )
    slugs_top = {str(a.get("slug")) for a in top}
    esperados = set(caso["expected_slugs"])
    assert slugs_top & esperados, (
        f"pregunta={caso['pregunta']!r} top={slugs_top} esperado={esperados}"
    )


def test_route_key_terceros_y_productos():
    assert route_key_desde_slug("terceros") == "Terceros"
    assert route_key_desde_slug("productos") == "Productos"
