"""Consulta del valor de ley vigente a una fecha."""

# pylint: disable=redefined-outer-name

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.models import ValorLey
from ewoa.nomina.tests.conftest import grant_nomina_permissions
from ewoa.users.tests.factories import UserFactory

URL = "/api/nomina/valores-ley/vigente/"


def _fila(codigo, fecha, valor):
    return ValorLey.objects.create(
        codigo=codigo,
        fecha=fecha,
        valor=Decimal(valor),
        activo=True,
    )


@pytest.mark.django_db
def test_vigente_toma_la_fila_en_vigor(api_client, nomina_user):
    user = grant_nomina_permissions(nomina_user, "view_valorley")
    _fila(ValorLey.Codigo.SMLV, date(2031, 1, 1), "1750905")
    _fila(ValorLey.Codigo.SMLV, date(2031, 7, 1), "1800000")
    api_client.force_authenticate(user=user)

    res = api_client.get(
        URL, {"codigo": "SMLV", "fecha": "2031-06-01"}
    )
    assert res.status_code == 200, res.data
    assert res.data["fecha"] == "2031-01-01"
    assert Decimal(res.data["valor"]) == Decimal("1750905")

    invalida = api_client.get(URL, {"codigo": "SMLV", "fecha": "06-01"})
    assert invalida.status_code == 400
    assert invalida.data["errors"][0]["field"] == "fecha"


@pytest.mark.django_db
def test_vigente_rechaza_codigo_y_fecha_sin_fila(api_client, nomina_user):
    user = grant_nomina_permissions(nomina_user, "view_valorley")
    api_client.force_authenticate(user=user)

    codigo = api_client.get(URL, {"codigo": "NO-EXISTE", "fecha": "2026-01-01"})
    assert codigo.status_code == 400
    assert codigo.data["errors"][0]["field"] == "codigo"

    vacia = api_client.get(URL, {"codigo": "SMLV", "fecha": "1900-01-01"})
    assert vacia.status_code == 400
    assert vacia.data["errors"][0]["code"] == "NOM_014"


@pytest.mark.django_db
def test_vigente_exige_permiso(api_client):
    api_client.force_authenticate(user=UserFactory())
    res = api_client.get(URL, {"codigo": "SMLV", "fecha": "2026-06-01"})
    assert res.status_code == 403


@pytest.mark.django_db
def test_vigente_lo_consulta_quien_crea_contratos(api_client, nomina_user):
    _fila(ValorLey.Codigo.SMLV, date(2032, 1, 1), "1750905")
    api_client.force_authenticate(user=nomina_user)
    res = api_client.get(URL, {"codigo": "SMLV", "fecha": "2032-06-01"})
    assert res.status_code == 200, res.data
    assert Decimal(res.data["valor"]) == Decimal("1750905")
