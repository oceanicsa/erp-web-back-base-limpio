"""Tests de paginación y filtros."""

import pytest

from ewoa.inventory.tests.factories import ProductoFactory
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.utils.paginacion import (
    metadatos_paginacion,
    normalizar_offset,
    paginar_queryset,
)

pytestmark = pytest.mark.django_db


def test_normalizar_offset_rechaza_negativo():
    with pytest.raises(ErrorMcp) as excinfo:
        normalizar_offset(-5)

    assert excinfo.value.codigo == CodigoError.PARAMETROS_INVALIDOS


def test_normalizar_offset_acepta_cero_y_enteros_validos():
    assert normalizar_offset("10") == 10
    assert normalizar_offset(None) == 0
    assert normalizar_offset(0) == 0


def test_paginar_queryset_indica_hay_mas():
    for indice in range(5):
        ProductoFactory(codigo=f"PG{indice}", descripcion=f"P {indice}")

    from ewoa.inventory.models.productos import Producto

    consulta = Producto.objects.order_by("id")
    filas, hay_mas = paginar_queryset(consulta, offset=0, limite=2)

    assert len(filas) == 2
    assert hay_mas is True


def test_metadatos_paginacion():
    meta = metadatos_paginacion(offset=10, limite=5, cantidad=5, hay_mas=False)

    assert meta == {
        "offset": 10,
        "limite": 5,
        "cantidad": 5,
        "hay_mas": False,
    }
