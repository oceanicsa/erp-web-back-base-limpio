"""Rutas permitidas en proxy /api-admin hacia admin-back."""

from ewoa.core.views.admin_back_proxy import ALLOWED_PREFIXES


def test_proxy_permite_planes_ia_consultas():
    assert "internal/planes-ia-consultas/" in ALLOWED_PREFIXES


def test_proxy_permite_terminos_plan():
    assert "internal/terminos/" in ALLOWED_PREFIXES
