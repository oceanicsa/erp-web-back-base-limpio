# pylint: disable=redefined-outer-name
from ewoa.agenda.services.servicio_config_service import AgendaServicioConfigService
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.tests.factories import ProductoFactory


def test_listar_sincroniza_productos_tipo_servicio(db):
    tipo = TipoDeInventarioFactory(es_servicio=True, activo=True)
    producto = ProductoFactory(tipo_inventario=tipo, activo=True)

    items = AgendaServicioConfigService.listar()

    assert len(items) == 1
    assert items[0]["producto_id"] == producto.id
    assert items[0]["agendable"] is False