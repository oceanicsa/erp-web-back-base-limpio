"""Plantillas Excel sin columna código + auto-asignación."""

import pytest

from ewoa.core.models.condicion_pago import CondicionPago
from ewoa.core.models.mixins import serializar_titulos_campos_importar
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.importer.codigo_auto import (
    asegurar_codigo_en_campos,
    excluir_codigo_catalogo_de_campos,
    generar_siguiente_codigo,
)
from ewoa.inventory.models.medio_pago import MedioDePago
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "modelo",
    [Producto, TipoDocumento, MedioDePago, CondicionPago, UnidadDeMedida],
)
def test_plantilla_no_incluye_codigo_catalogo(modelo):
    campos = modelo.obtener_campos_importar()
    assert all(c.llave != "codigo" for c in campos)
    filtrados = excluir_codigo_catalogo_de_campos(campos)
    assert all(c.llave != "codigo" for c in filtrados)
    titulos = serializar_titulos_campos_importar(campos)
    assert not any(t.lower().startswith("código*") or t == "Código" for t in titulos)


def test_asegurar_codigo_asigna_cuando_vacio():
    campos = {"descripcion": "Pago 30 días", "dias": 30, "codigo": ""}
    asegurar_codigo_en_campos(CondicionPago, campos)
    assert campos["codigo"]
    assert not str(campos["codigo"]).startswith("tmp")


def test_generar_siguiente_codigo_unico():
    c1 = generar_siguiente_codigo(CondicionPago)
    CondicionPago.objects.create(codigo=c1, descripcion="Cond A", dias=0)
    c2 = generar_siguiente_codigo(CondicionPago)
    assert c1 != c2
