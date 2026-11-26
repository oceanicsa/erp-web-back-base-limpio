"""Peek de siguiente número en CxC, CxP y recibos POS."""

import pytest

from ewoa.cxc.models import ConsecutivoReciboCxc
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.cxp.models import ConsecutivoEgresoCxp
from ewoa.cxp.services.comprobante_egreso_cxp_service import ComprobanteEgresoCxpService
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.models.recibos_ingreso_egreso import (
    PosConsecutivoReciboEgreso,
    PosConsecutivoReciboIngreso,
)
from ewoa.pos.services.recibo_egreso_services import PosReciboEgresoService
from ewoa.pos.services.recibo_ingreso_services import PosReciboIngresoService


@pytest.mark.django_db
def test_cxc_peek_siguiente_numero_sin_incrementar(admin):
    bodega = BodegaFactory()
    ConsecutivoReciboCxc.objects.create(bodega=bodega, consecutivo=10)
    svc = ReciboCxcService()

    n1 = svc.obtener_numero_sugerido(
        admin, tipo_documento="recibo", bodega_id=bodega.id
    )
    n2 = svc.obtener_numero_sugerido(
        admin, tipo_documento="recibo", bodega_id=bodega.id
    )

    assert n1 == 11
    assert n2 == 11
    assert ConsecutivoReciboCxc.objects.get(bodega=bodega).consecutivo == 10


@pytest.mark.django_db
def test_cxc_siguiente_numero_api(api_client, admin):
    api_client.force_authenticate(user=admin)
    bodega = BodegaFactory()
    ConsecutivoReciboCxc.objects.create(bodega=bodega, consecutivo=5)

    response = api_client.get(
        "/api/cxc/recibo/siguiente-numero/",
        {"tipo_documento": "recibo", "bodega": bodega.id},
    )

    assert response.status_code == 200
    assert response.data["data"]["numero"] == 6


@pytest.mark.django_db
def test_cxp_peek_siguiente_numero_sin_incrementar(admin):
    bodega = BodegaFactory()
    ConsecutivoEgresoCxp.objects.create(bodega=bodega, consecutivo=7)

    n1 = ComprobanteEgresoCxpService.obtener_numero_sugerido(
        admin, tipo_documento="comprobante-egreso", bodega_id=bodega.id
    )
    n2 = ComprobanteEgresoCxpService.obtener_numero_sugerido(
        admin, tipo_documento="comprobante-egreso", bodega_id=bodega.id
    )

    assert n1 == 8
    assert n2 == 8
    assert ConsecutivoEgresoCxp.objects.get(bodega=bodega).consecutivo == 7


@pytest.mark.django_db
def test_cxp_siguiente_numero_api(api_client, admin):
    api_client.force_authenticate(user=admin)
    bodega = BodegaFactory()
    ConsecutivoEgresoCxp.objects.create(bodega=bodega, consecutivo=3)

    response = api_client.get(
        "/api/cxp/comprobante-egreso/siguiente-numero/",
        {"tipo_documento": "comprobante-egreso", "bodega": bodega.id},
    )

    assert response.status_code == 200
    assert response.data["data"]["numero"] == 4


@pytest.mark.django_db
def test_pos_ingreso_peek_siguiente_numero(admin):
    bodega = BodegaFactory(activo=True)
    PosConsecutivoReciboIngreso.objects.create(bodega=bodega, consecutivo=20)

    n1 = PosReciboIngresoService.obtener_numero_sugerido(admin, bodega.id)
    n2 = PosReciboIngresoService.obtener_numero_sugerido(admin, bodega.id)

    assert n1 == 21
    assert n2 == 21
    assert PosConsecutivoReciboIngreso.objects.get(bodega=bodega).consecutivo == 20


@pytest.mark.django_db
def test_pos_egreso_peek_siguiente_numero(admin):
    bodega = BodegaFactory(activo=True)
    PosConsecutivoReciboEgreso.objects.create(bodega=bodega, consecutivo=2)

    n1 = PosReciboEgresoService.obtener_numero_sugerido(admin, bodega.id)
    assert n1 == 3
    assert PosConsecutivoReciboEgreso.objects.get(bodega=bodega).consecutivo == 2


@pytest.mark.django_db
def test_pos_ingreso_siguiente_numero_api(api_client, admin):
    api_client.force_authenticate(user=admin)
    bodega = BodegaFactory(activo=True)
    PosConsecutivoReciboIngreso.objects.create(bodega=bodega, consecutivo=9)

    response = api_client.get(
        "/api/pos/recibo-ingreso/siguiente-numero/",
        {"bodega": bodega.id},
    )

    assert response.status_code == 200
    assert response.data["data"]["numero"] == 10
