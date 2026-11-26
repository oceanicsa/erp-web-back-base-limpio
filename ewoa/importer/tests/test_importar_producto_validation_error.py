"""
ValidationError en importación de productos no debe tumbar el proceso.
"""

from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from ewoa.core.tests.factories import UnidadDeMedidaFactory
from ewoa.importer.models.inventory import ImportarInventoryProducto
from ewoa.importer.utils import add_or_create_from_excel
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.tests.factories import DianTarifaIvaFactory

pytestmark = pytest.mark.django_db


def _excel_producto_una_fila(fila_por_llave: dict) -> BytesIO:
    campos = Producto.obtener_campos_importar()
    wb = Workbook()
    ws = wb.active
    ws.append([str(c.titulo) for c in campos])
    ws.append([fila_por_llave.get(c.llave, "") for c in campos])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_importar_producto_validation_error_cantidad_unidades_reporta_fila():
    UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    DianTarifaIvaFactory(descripcion="IVA 19", porcentaje=Decimal("19"))

    fila = {
        "descripcion": "Producto cantidad unidades invalida QA",
        "tarifa_iva_descripcion": "19",
        "unidad_medida_descripcion": "Unidad",
        "maneja_existencias": True,
        "cantidad_de_unidades": 1_234_567,
    }

    resultado = add_or_create_from_excel(
        _excel_producto_una_fila(fila),
        ImportarInventoryProducto,
        None,
    )

    assert resultado["cant_creados"] == 0
    assert resultado["cant_con_error"] == 1
    assert not Producto.objects.filter(descripcion=fila["descripcion"]).exists()
    errores = resultado["errores_detalle"]
    assert len(errores) == 1
    assert "6 dígitos" in errores[0]["error"].lower()


def test_importar_producto_tarifa_inc_cero_como_vacio():
    UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    DianTarifaIvaFactory(descripcion="IVA 19", porcentaje=Decimal("19"))

    fila = {
        "descripcion": "Producto sin INC con cero en Excel",
        "tarifa_iva_descripcion": "19",
        "unidad_medida_descripcion": "Unidad",
        "tarifa_inc_descripcion": 0,
        "maneja_existencias": True,
    }

    resultado = add_or_create_from_excel(
        _excel_producto_una_fila(fila),
        ImportarInventoryProducto,
        None,
    )

    assert resultado["cant_creados"] == 1
    assert resultado["cant_con_error"] == 0
    producto = Producto.objects.get(descripcion=fila["descripcion"])
    assert producto.tarifa_inc_id is None
