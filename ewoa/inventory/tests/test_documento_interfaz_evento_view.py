import pytest
from django.urls import resolve


def test_route_cerrar_edicion_exists():
    match = resolve("/api/inventario/documentos-inv/1/cerrar_edicion/")
    assert match.url_name == "documentos-inv-cerrar-edicion"


def test_route_abrir_edicion_exists():
    match = resolve("/api/inventario/documentos-inv/1/abrir_edicion/")
    assert match.url_name == "documentos-inv-abrir-edicion"
