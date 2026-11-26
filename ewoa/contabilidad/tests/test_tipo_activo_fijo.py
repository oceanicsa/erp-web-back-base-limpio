"""Pruebas — consulta tipos de activo = reglas depreciación (solo lectura)."""

from decimal import Decimal

import pytest

from ewoa.contabilidad.tests.factories import ReglaDepreciacionActivoFijoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/tipo-activo-fijo/"
URL_REGLA = "/api/contabilidad/regla-depreciacion-activo-fijo/"


def _crear_tipo(
    *,
    codigo: str,
    descripcion: str,
    activo: bool = True,
    vida_util: int = 120,
    coeficiente: str = "10.000000",
):
    return ReglaDepreciacionActivoFijoFactory(
        codigo=codigo,
        descripcion=descripcion,
        vida_util_meses=vida_util,
        coeficiente_anual=Decimal(coeficiente),
        activo=activo,
    )


@pytest.mark.django_db
def test_listar_solo_activos_por_defecto(api_client, admin):
    _crear_tipo(codigo="MUEB", descripcion="Muebles y enseres", activo=True)
    _crear_tipo(codigo="VEHV", descripcion="Vehículos viejos", activo=False)
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL)

    assert response.status_code == 200
    assert "Tipos de activo" in response.data["message"]
    descripciones = [item["descripcion"] for item in response.data["data"]]
    assert descripciones == ["Muebles y enseres"]


@pytest.mark.django_db
def test_alias_ruta_regla_depreciacion(api_client, admin):
    _crear_tipo(codigo="COMP", descripcion="Equipos de computación")
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL_REGLA)
    assert response.status_code == 200
    assert len(response.data["data"]) == 1
    assert response.data["data"][0]["codigo"] == "COMP"


@pytest.mark.django_db
def test_listar_incluye_inactivos_con_activo_false(api_client, admin):
    _crear_tipo(codigo="MUEB", descripcion="Muebles y enseres", activo=True)
    _crear_tipo(codigo="VEHV", descripcion="Vehículos viejos", activo=False)
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL, {"activo": "false"})

    assert response.status_code == 200
    descripciones = {item["descripcion"] for item in response.data["data"]}
    assert descripciones == {"Muebles y enseres", "Vehículos viejos"}


@pytest.mark.django_db
def test_obtener_inactivo_por_id(api_client, admin):
    registro = _crear_tipo(codigo="VEHV", descripcion="Vehículos viejos", activo=False)
    api_client.force_authenticate(user=admin)

    response = api_client.get(f"{URL}{registro.id}/")

    assert response.status_code == 200
    assert response.data["data"]["id"] == registro.id
    assert response.data["data"]["activo"] is False
    assert response.data["data"]["vida_util"] == 120
    assert Decimal(str(response.data["data"]["coeficiente"])) == Decimal("10.000000")


@pytest.mark.django_db
def test_post_retorna_405(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.post(URL, {"descripcion": "X"}, format="json")

    assert response.status_code == 405


@pytest.mark.django_db
def test_consulta_sin_permiso(api_client):
    _crear_tipo(codigo="MUEB", descripcion="Muebles")
    user = UserFactory()
    api_client.force_authenticate(user=user)

    response = api_client.get(URL)

    assert response.status_code == 403


@pytest.mark.django_db
def test_obtener_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.get(f"{URL}999999/")

    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "REGRDEP_003"


@pytest.mark.django_db
def test_sin_autenticacion_retorna_403(api_client):
    response = api_client.get(URL)

    assert response.status_code in (401, 403)
