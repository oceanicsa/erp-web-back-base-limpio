"""Limpieza de asignaciones PrintNode al activar PrintBridge."""

import pytest

from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion
from ewoa.pos.services.printnode_asignaciones_cleanup import (
    limpiar_asignaciones_printnode,
)
from ewoa.pos.tests.factories import PosKdsSeccionFactory


@pytest.mark.django_db
def test_limpiar_asignaciones_printnode_borra_kds_y_bodega():
    seccion = PosKdsSeccionFactory(impresora_id=9001, nombre_impresora="PN-KDS")
    bodega = BodegaFactory()
    PosBodegaConfiguracion.objects.create(
        bodega=bodega,
        impresora_id=9002,
        nombre_impresora="PN-MON",
    )

    stats = limpiar_asignaciones_printnode()

    assert stats["kds_secciones"] == 1
    assert stats["bodegas_configuracion"] == 1
    seccion.refresh_from_db()
    assert seccion.impresora_id is None
    assert seccion.nombre_impresora is None
    cfg = PosBodegaConfiguracion.objects.get(bodega=bodega)
    assert cfg.impresora_id is None
    assert cfg.nombre_impresora is None
