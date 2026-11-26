from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja, ReciboCaja
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory


def _grant_perm(user, codename, model):
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxc",
        content_type__model=model,
    )
    user.user_permissions.add(perm)


def _crear_recibo_con_caja(user, bodega, tercero, cuenta, monto: str):
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Recibo con caja",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": monto}
        ],
        "facturas_pagadas": [],
    }
    return ReciboCxcService().create_recibo(user, payload)["data"]["id"]


def _crear_recibo_sin_caja(bodega, tercero):
    return ReciboCaja.objects.create(
        bodega=bodega,
        tercero=tercero,
        tipo_documento_recibo="recibo",
        numero_recibo=99901,
        fecha="2026-04-10",
        descripcion="Sin líneas de caja",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
    )


@pytest.mark.django_db
def test_list_recibo_filtra_estado_historial_sin_pago():
    user = UserFactory()
    _grant_perm(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja test", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="901",
        activo=True,
    )
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _crear_recibo_con_caja(user, bodega, tercero, cuenta, "10000")
    sin_pago = _crear_recibo_sin_caja(bodega, tercero)

    client = APIClient()
    client.force_authenticate(user=user)
    url = reverse("cxc-recibo-list")
    resp = client.get(url, {"estado_historial": "sin_pago", "anulado": "false"})
    assert resp.status_code == status.HTTP_200_OK
    ids = {r["id"] for r in resp.data["results"]}
    assert sin_pago.id in ids
    assert len(ids) == 1
    assert resp.data["results"][0]["estado_historial"] == "sin_pago"


@pytest.mark.django_db
def test_list_recibo_estado_historial_invalido_400():
    user = UserFactory()
    _grant_perm(user, "view_recibocaja", "recibocaja")
    client = APIClient()
    client.force_authenticate(user=user)
    url = reverse("cxc-recibo-list")
    resp = client.get(url, {"estado_historial": "borrador"})
    assert resp.status_code == status.HTTP_400_BAD_REQUEST