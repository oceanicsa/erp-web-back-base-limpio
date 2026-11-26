"""Actualización de dirección en sede de agenda (bodega de inventario)."""

import pytest

from ewoa.agenda.services.sede_service import AgendaBodegaService
from ewoa.inventory.models.bodega import Bodega


@pytest.mark.django_db
def test_actualizar_sede_persiste_direccion(agenda_base):
    bodega = agenda_base["bodega"]
    bodega.direccion = "Cl 89 # 7-47"
    bodega.save(update_fields=["direccion"])

    out = AgendaBodegaService.actualizar(
        bodega.pk,
        {"activa": True, "direccion": "Cl 89 # 7-473"},
    )

    assert out["direccion"] == "Cl 89 # 7-473"
    assert (
        Bodega.objects.values_list("direccion", flat=True).get(pk=bodega.pk)
        == "Cl 89 # 7-473"
    )