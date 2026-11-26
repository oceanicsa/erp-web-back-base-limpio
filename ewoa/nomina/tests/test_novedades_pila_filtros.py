"""Filtros de la lista de novedades PILA."""

# pylint: disable=redefined-outer-name

from datetime import date

import pytest

from ewoa.nomina.models import NominaNovedadPila, TipoNovedadPila
from ewoa.nomina.tests.conftest import crear_empleado, grant_nomina_permissions

URL = "/api/nomina/novedades-pila/"


def _usuario(nomina_user):
    return grant_nomina_permissions(nomina_user, "liquidar")


def _novedad(empleado, tipo, inicio, fin):
    return NominaNovedadPila.objects.create(
        tipo=tipo,
        empleado=empleado,
        anio=inicio.year,
        mes=inicio.month,
        fecha_inicio=inicio,
        fecha_fin=fin,
        dias=(fin - inicio).days + 1,
    )


@pytest.mark.django_db
def test_la_lista_filtra_tipo_empleado_y_fechas(api_client, nomina_user):
    user = _usuario(nomina_user)
    ana = crear_empleado(user, "610200301", nombre1="Ana", apellido1="Pila")
    luis = crear_empleado(user, "610200302", nombre1="Luis", apellido1="Pila")
    comun = TipoNovedadPila.objects.create(
        codigo="F18A", descripcion="Filtro comun 18"
    )
    laboral = TipoNovedadPila.objects.create(
        codigo="F18B", descripcion="Filtro laboral 18"
    )
    de_ana = _novedad(ana, comun, date(2026, 9, 2), date(2026, 9, 4))
    _novedad(luis, laboral, date(2026, 9, 10), date(2026, 9, 12))
    api_client.force_authenticate(user=user)

    por_tipo = api_client.get(URL, {"tipo": comun.pk})
    assert por_tipo.status_code == 200
    assert [fila["id"] for fila in por_tipo.data] == [de_ana.pk]

    por_empleado = api_client.get(URL, {"empleado": ana.pk})
    assert [fila["id"] for fila in por_empleado.data] == [de_ana.pk]

    por_fechas = api_client.get(
        URL, {"fecha_desde": "2026-09-03", "fecha_hasta": "2026-09-06"}
    )
    assert [fila["id"] for fila in por_fechas.data] == [de_ana.pk]

    invalida = api_client.get(URL, {"fecha_desde": "09-03"})
    assert invalida.status_code == 400
    assert invalida.data["errors"][0]["field"] == "fecha_desde"
