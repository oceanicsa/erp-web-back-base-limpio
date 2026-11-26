# pylint: disable=redefined-outer-name
"""El módulo de nómina se exige en salario, configuración y descargas."""

import pytest

from ewoa.nomina.tests.conftest import grant_nomina_permissions


def _sin_modulo(self, request, view):
    if request.method in ("GET", "HEAD", "OPTIONS") and not getattr(
        self, "exigir_en_lectura", False
    ):
        return True
    return False


@pytest.fixture
def usuario(nomina_user):
    return grant_nomina_permissions(
        nomina_user,
        "add_sueldoempleado",
        "view_nominaempresaconfig",
        "change_nominaempresaconfig",
        "liquidar",
    )


@pytest.mark.django_db
def test_sin_modulo_rechaza_escritura_y_descarga_y_deja_listar(
    api_client, usuario, monkeypatch
):
    monkeypatch.setattr(
        (
            "ewoa.core.permissions.plan_permissions."
            "RequireModuloNominaPermission.has_permission"
        ),
        _sin_modulo,
    )
    api_client.force_authenticate(user=usuario)

    salario = api_client.post("/api/nomina/sueldos/", {}, format="json")
    config = api_client.patch(
        "/api/nomina/config-empresa/1/",
        {"exoneracion_114_1": True},
        format="json",
    )
    desprendible = api_client.get(
        "/api/nomina/informes/desprendible/", {"encabezado": 1}
    )
    archivo = api_client.get("/api/nomina/pila/1/archivo/")
    listado = api_client.get("/api/nomina/pila/")

    assert salario.status_code == 403
    assert config.status_code == 403
    assert desprendible.status_code == 403
    assert archivo.status_code == 403
    assert listado.status_code == 200
