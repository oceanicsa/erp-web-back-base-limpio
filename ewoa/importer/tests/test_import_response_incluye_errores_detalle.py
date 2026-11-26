"""
La importación genérica debe exponer errores_detalle en contadores (respuesta API).
"""

from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from ewoa.core.tests.factories import UnidadDeMedidaFactory
from ewoa.importer.models.inventory import ImportarInventoryProducto
from ewoa.importer.tests.test_importar_producto_validation_error import (
    _excel_producto_una_fila,
)
from ewoa.importer.utils import add_or_create_from_excel_handling_exceptions
from ewoa.inventory.tests.factories import DianTarifaIvaFactory

pytestmark = pytest.mark.django_db


def test_handling_exceptions_expone_errores_detalle_en_contadores(
    django_user_model,
    rf,
):
    UnidadDeMedidaFactory(codigo="UND", descripcion="Unidad")
    DianTarifaIvaFactory(descripcion="IVA 19", porcentaje=Decimal("19"))

    fila = {
        "descripcion": "Producto cantidad unidades invalida QA",
        "tarifa_iva_descripcion": "19",
        "unidad_medida_descripcion": "Unidad",
        "maneja_existencias": True,
        "cantidad_de_unidades": 1_234_567,
    }
    excel_bytes = _excel_producto_una_fila(fila).read()
    uploaded = SimpleUploadedFile(
        "productos.xlsx",
        excel_bytes,
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )

    user = django_user_model.objects.create_user(
        username="import_qa",
        password="testpass123",
    )
    request = rf.post("/importar/", data={}, content_type="multipart")
    request.user = user
    request.FILES["file"] = uploaded

    success, _error, contadores = add_or_create_from_excel_handling_exceptions(
        request=request,
        import_model=ImportarInventoryProducto,
    )

    assert success is True
    assert contadores["cant_con_error"] >= 1
    detalle = contadores.get("errores_detalle") or []
    assert len(detalle) >= 1
    assert detalle[0].get("error")