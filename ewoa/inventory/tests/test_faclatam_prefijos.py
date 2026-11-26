"""Tests para la utilidad de prefijos FacLatam (NC/ND, ancho fijo 4)."""

import pytest

from ewoa.inventory.utils.faclatam_prefijos import (
    prefijo_faclatam_nota_credito_desde_facturacion,
    prefijo_para_nc_faclatam,
    prefijo_para_nd_faclatam,
)


@pytest.mark.parametrize(
    "prefijo_bodega,esperado",
    [
        ("B", "B-NC"),
        ("BU", "BUNC"),
        ("BUT", "BUTC"),
        ("BUTO", "BUTO"),
        ("BUTOP", "BUTO"),
        (".", "ZZNC"),
        ("..", "ZZNC"),
        ("", "NC"),
        (None, "NC"),
        ("  BU  ", "BUNC"),
    ],
)
def test_prefijo_para_nc_faclatam(prefijo_bodega, esperado):
    assert prefijo_para_nc_faclatam(prefijo_bodega) == esperado


@pytest.mark.parametrize(
    "prefijo_bodega,esperado",
    [
        ("B", "B-ND"),
        ("BU", "BUND"),
        ("BUT", "BUTD"),
        ("BUTO", "BUTO"),
        ("BUTOP", "BUTO"),
        (".", "ZZND"),
        ("..", "ZZND"),
        ("", "ND"),
        (None, "ND"),
        ("  BU  ", "BUND"),
    ],
)
def test_prefijo_para_nd_faclatam(prefijo_bodega, esperado):
    assert prefijo_para_nd_faclatam(prefijo_bodega) == esperado


@pytest.mark.parametrize(
    "prefijo_bodega",
    ["B", "BU", "BUT", "BUTO", "BUTOP", "."],
)
def test_prefijo_ancho_maximo_4(prefijo_bodega):
    assert len(prefijo_para_nc_faclatam(prefijo_bodega)) <= 4
    assert len(prefijo_para_nd_faclatam(prefijo_bodega)) <= 4


def test_prefijo_nc_envio_usa_prefijo_facturacion_sobre_bodega():
    assert prefijo_faclatam_nota_credito_desde_facturacion("BU", "01") == "BUNC"
    assert prefijo_faclatam_nota_credito_desde_facturacion("", "01") == "01NC"
