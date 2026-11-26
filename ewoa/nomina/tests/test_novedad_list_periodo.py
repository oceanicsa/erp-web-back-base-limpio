# pylint: disable=redefined-outer-name
"""Listado API de novedades por intersección de período."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.models import NominaConcepto, NominaNovedad
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion

URL_LIST = "/api/nomina/novedades/"


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="List periodo test",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


@pytest.fixture
def usuario_list(nomina_user):
    return grant_nomina_permissions(nomina_user, "view_nominanovedad")


@pytest.mark.django_db
def test_lista_novedades_por_interseccion_periodo_mensual(
    api_client, usuario_list, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(
        usuario_list, "930100401", nombre1="Drawer", apellido1="Q"
    )
    crear_contrato(
        usuario_list,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=date(2026, 9, 1),
        fecha_fin=date(2026, 9, 15),
        cantidad=Decimal("1"),
    )
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=date(2026, 9, 16),
        fecha_fin=date(2026, 9, 30),
        cantidad=Decimal("2"),
    )
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
        cantidad=Decimal("1"),
    )
    api_client.force_authenticate(user=usuario_list)
    response = api_client.get(
        URL_LIST,
        {
            "empleado": empleado.pk,
            "periodo_inicio": "2026-09-01",
            "periodo_fin": "2026-09-30",
        },
    )
    assert response.status_code == 200, response.data
    ids = {fila["id"] for fila in response.data["results"]}
    assert len(ids) == 2


@pytest.mark.django_db
def test_lista_novedades_por_rango_de_pantalla(
    api_client, usuario_list, catalogos_mensual
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(
        usuario_list, "930100402", nombre1="Filtro", apellido1="Rango"
    )
    crear_contrato(
        usuario_list,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    hedo = NominaConcepto.objects.get(codigo="HEDO")
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=date(2026, 9, 1),
        fecha_fin=date(2026, 9, 15),
        cantidad=Decimal("1"),
    )
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=date(2026, 9, 16),
        fecha_fin=date(2026, 9, 30),
        cantidad=Decimal("2"),
    )
    NominaNovedad.objects.create(
        empleado=empleado,
        concepto=hedo,
        fecha_inicio=date(2026, 10, 1),
        fecha_fin=date(2026, 10, 15),
        cantidad=Decimal("1"),
    )
    api_client.force_authenticate(user=usuario_list)
    desde = api_client.get(
        URL_LIST,
        {"empleado": empleado.pk, "fecha_desde": "2026-09-16"},
    )
    assert desde.status_code == 200, desde.data
    assert len(desde.data["results"]) == 2
    hasta = api_client.get(
        URL_LIST,
        {"empleado": empleado.pk, "fecha_hasta": "2026-09-15"},
    )
    assert hasta.status_code == 200, hasta.data
    assert len(hasta.data["results"]) == 1
    ambos = api_client.get(
        URL_LIST,
        {
            "empleado": empleado.pk,
            "concepto": hedo.pk,
            "fecha_desde": "2026-09-16",
            "fecha_hasta": "2026-09-30",
        },
    )
    assert ambos.status_code == 200, ambos.data
    assert len(ambos.data["results"]) == 1
