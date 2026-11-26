"""
Tests — helpers facturación masiva.
"""

from decimal import Decimal

import pytest

from rest_framework.exceptions import APIException

from ewoa.inventory.services.facturacion_masiva_helpers import (
    mensaje_excepcion_proceso_fm,
    resolver_bodega_id_por_prefijo,
    resolver_cantidad_producto,
    resolver_precio_venta_producto,
)
from ewoa.inventory.tests.factories import BodegaFactory, ProductoFactory

pytestmark = pytest.mark.django_db


def test_resolver_cantidad_default_uno():
    assert resolver_cantidad_producto(None) == Decimal("1")
    assert resolver_cantidad_producto(Decimal("2.5")) == Decimal("2.5")


def test_resolver_precio_desde_config():
    producto = ProductoFactory()
    assert resolver_precio_venta_producto(producto, Decimal("99")) == Decimal("99")


def test_resolver_bodega_por_prefijo():
    bodega = BodegaFactory(prefijo="Z9")
    assert resolver_bodega_id_por_prefijo("Z9") == bodega.id
    assert resolver_bodega_id_por_prefijo("") is None


def test_mensaje_excepcion_proceso_fm_api():
    class Demo(APIException):
        status_code = 400

        def __init__(self):
            super().__init__(
                detail={
                    "message": "Raíz",
                    "errors": [{"message": "Ya existe SN-1."}],
                }
            )

    assert mensaje_excepcion_proceso_fm(Demo()) == "Ya existe SN-1."


def test_mensaje_excepcion_oculta_texto_tecnico_transaccion():
    from django.db.transaction import TransactionManagementError
    from rest_framework.exceptions import APIException

    class Demo(APIException):
        status_code = 400

        def __init__(self):
            super().__init__(
                detail={
                    "message": "Error",
                    "errors": [
                        {
                            "message": (
                                "An error occurred in the current transaction. "
                                "You can't execute queries until the end of "
                                "the 'atomic' block."
                            ),
                            "solution": "Reintente generar la factura.",
                        }
                    ],
                }
            )

    assert mensaje_excepcion_proceso_fm(Demo()) == "Reintente generar la factura."
    tme = mensaje_excepcion_proceso_fm(
        TransactionManagementError("atomic block")
    )
    assert "atomic" not in tme.lower()
    assert "transaction" not in tme.lower()
