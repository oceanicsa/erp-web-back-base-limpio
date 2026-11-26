"""Disponibilidad de mesa antes de menú QR."""

from datetime import date

import pytest

from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.pos.tests.factories import PosSeccionMesaFactory
from ewoa.pos_qr.errors.errores_qr_order import QrMesaOcupadaError
from ewoa.pos_qr.services.qr_mesa_availability_service import QrMesaAvailabilityService
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_mesa_libre_no_ocupada():
    mesa = PosSeccionMesaFactory()
    bodega = mesa.seccion_bodega.bodega
    user = UserFactory(bodega=bodega)
    assert not QrMesaAvailabilityService.mesa_ocupada_por_cuenta_mesero(
        mesa_id=mesa.id,
        bodega_id=bodega.id,
        actor=user,
    )


@pytest.mark.django_db
def test_mesa_con_cuenta_mesero_bloqueada():
    mesa = PosSeccionMesaFactory()
    bodega = mesa.seccion_bodega.bodega
    user = UserFactory(bodega=bodega)
    DocumentoFactory(
        mesa=mesa,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
        fecha=date.today(),
        qr_awaiting_payment=False,
    )
    assert QrMesaAvailabilityService.mesa_ocupada_por_cuenta_mesero(
        mesa_id=mesa.id,
        bodega_id=bodega.id,
        actor=user,
    )


@pytest.mark.django_db
def test_mesa_solo_awaiting_payment_qr_no_bloqueada():
    mesa = PosSeccionMesaFactory()
    bodega = mesa.seccion_bodega.bodega
    user = UserFactory(bodega=bodega)
    DocumentoFactory(
        mesa=mesa,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
        fecha=date.today(),
        qr_awaiting_payment=True,
    )
    assert not QrMesaAvailabilityService.mesa_ocupada_por_cuenta_mesero(
        mesa_id=mesa.id,
        bodega_id=bodega.id,
        actor=user,
    )


@pytest.mark.django_db
def test_assert_mesa_disponible_lanza_error():
    mesa = PosSeccionMesaFactory()
    bodega = mesa.seccion_bodega.bodega
    user = UserFactory(bodega=bodega)
    DocumentoFactory(
        mesa=mesa,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
        fecha=date.today(),
    )
    with pytest.raises(QrMesaOcupadaError):
        QrMesaAvailabilityService.assert_mesa_disponible_para_comensal(
            mesa_id=mesa.id,
            bodega_id=bodega.id,
            actor=user,
        )
