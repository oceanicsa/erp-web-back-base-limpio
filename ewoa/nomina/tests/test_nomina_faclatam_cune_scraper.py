"""
Tests scrap CUNE DIAN.
"""

from ewoa.nomina.services.faclatam.cune_scraper import (
    _extraer_cune_html,
    scrap_cune_catalogo_dian,
)


def test_extraer_cune_desde_html_ipc():
    cune_esperado = "abc123def456" * 8
    html = '<span class="cufe-text"><span>CUFE:</span>' + cune_esperado + "<br/></span>"
    cune = _extraer_cune_html(html)
    assert cune == cune_esperado


def test_scrap_retorna_none_sin_http(monkeypatch):
    monkeypatch.setattr(
        "ewoa.nomina.services.faclatam.cune_scraper._fetch_cune",
        lambda _base, _tok: None,
    )
    assert scrap_cune_catalogo_dian("token") is None
