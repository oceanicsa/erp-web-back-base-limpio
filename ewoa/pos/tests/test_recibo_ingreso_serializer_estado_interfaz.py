"""Serializer POS expone estado_interfaz_contabilidad."""

from datetime import date

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.tests.factories import BodegaFactory, FormaDePagoFactory
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices,
    PosReciboIngreso,
)
from ewoa.pos.serializers.recibo_ingreso import PosReciboIngresoReadSerializer
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_pos_recibo_ingreso_serializer_incluye_estado_interfaz():
    recibo = PosReciboIngreso.objects.create(
        bodega=BodegaFactory(),
        numero=1,
        fecha=date(2026, 10, 28),
        tercero=TerceroFactory(),
        forma_de_pago=FormaDePagoFactory(),
        valor=1000,
        anulado=False,
        usuario=UserFactory(),
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.INTERFAZADO,
    )
    data = PosReciboIngresoReadSerializer(recibo).data
    assert data["estado_interfaz_contabilidad"] == (
        EstadoInterfazContabilidadChoices.INTERFAZADO
    )
