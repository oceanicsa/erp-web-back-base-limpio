"""Tests — servicio y API de mapeo producto ↔ código proveedor."""

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.models.producto_tercero_mapeo import ProductoTerceroMapeo
from ewoa.inventory.services.producto_tercero_mapeo_service import (
    ProductoTerceroMapeoError,
    ProductoTerceroMapeoService,
)
from ewoa.inventory.tests.factories import ProductoFactory

pytestmark = pytest.mark.django_db


def _tercero_proveedor():
    return TerceroFactory(es_proveedor=True, es_cliente=False, activo=True)


def test_crear_mapeo_rechaza_duplicado(admin):
    tercero = _tercero_proveedor()
    producto = ProductoFactory(activo=True)
    ProductoTerceroMapeoService.crear_mapeo(
        admin,
        tercero_id=tercero.id,
        codigo_producto_proveedor="ABC001",
        producto_id=producto.id,
    )
    with pytest.raises(ProductoTerceroMapeoError) as exc:
        ProductoTerceroMapeoService.crear_mapeo(
            admin,
            tercero_id=tercero.id,
            codigo_producto_proveedor="ABC001",
            producto_id=producto.id,
        )
    assert exc.value.status_code == 409


def test_actualizar_mapeo_por_pk_no_crea_otra_fila(admin):
    tercero = _tercero_proveedor()
    producto_a = ProductoFactory(activo=True)
    producto_b = ProductoFactory(activo=True)
    creado = ProductoTerceroMapeoService.crear_mapeo(
        admin,
        tercero_id=tercero.id,
        codigo_producto_proveedor="COD-OLD",
        producto_id=producto_a.id,
    )
    mapeo_id = creado["data"]["id"]

    ProductoTerceroMapeoService.actualizar_mapeo(
        admin,
        ProductoTerceroMapeo.objects.get(pk=mapeo_id),
        tercero_id=tercero.id,
        codigo_producto_proveedor="CODNEW",
        producto_id=producto_b.id,
    )

    assert ProductoTerceroMapeo.objects.count() == 1
    mapeo = ProductoTerceroMapeo.objects.get(pk=mapeo_id)
    assert mapeo.codigo_producto_proveedor == "CODNEW"
    assert mapeo.producto_id == producto_b.id


def test_guardar_mapeo_upsert_para_flujo_xml(admin):
    tercero = _tercero_proveedor()
    producto_a = ProductoFactory(activo=True)
    producto_b = ProductoFactory(activo=True)

    ProductoTerceroMapeoService.guardar_mapeo(
        admin,
        tercero_id=tercero.id,
        codigo_producto_proveedor="X1",
        producto_id=producto_a.id,
    )
    ProductoTerceroMapeoService.guardar_mapeo(
        admin,
        tercero_id=tercero.id,
        codigo_producto_proveedor="X1",
        producto_id=producto_b.id,
    )

    assert ProductoTerceroMapeo.objects.count() == 1
    assert (
        ProductoTerceroMapeo.objects.get(
            tercero=tercero, codigo_producto_proveedor="X1"
        ).producto_id
        == producto_b.id
    )


def test_crear_mapeo_rechaza_tercero_no_proveedor(admin):
    tercero = TerceroFactory(es_proveedor=False, activo=True)
    producto = ProductoFactory(activo=True)
    with pytest.raises(ProductoTerceroMapeoError, match="proveedor"):
        ProductoTerceroMapeoService.crear_mapeo(
            admin,
            tercero_id=tercero.id,
            codigo_producto_proveedor="Z9",
            producto_id=producto.id,
        )
