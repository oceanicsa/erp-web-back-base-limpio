"""Tests — maestro activos fijos (HU-AF-02)."""

import pytest

from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.services.activo_fijo_service import ActivoFijoService
from ewoa.contabilidad.tests.factories import ReglaDepreciacionActivoFijoFactory

URL = "/api/contabilidad/activo-fijo/"


@pytest.fixture
def tipo_activo():
    return ReglaDepreciacionActivoFijoFactory(
        codigo="MUEB",
        descripcion="Muebles y enseres",
        vida_util_meses=120,
        coeficiente_anual="10.000000",
        activo=True,
    )


@pytest.fixture
def tipo_inactivo():
    return ReglaDepreciacionActivoFijoFactory(
        codigo="INAC",
        descripcion="Tipo inactivo AF",
        vida_util_meses=60,
        coeficiente_anual="20.000000",
        activo=False,
    )


@pytest.mark.django_db
def test_crear_exige_tipo_y_descripcion(api_client, admin, tipo_activo):
    api_client.force_authenticate(user=admin)

    sin_tipo = api_client.post(URL, {"descripcion": "Escritorio"}, format="json")
    assert sin_tipo.status_code == 400
    assert sin_tipo.data["errors"][0]["code"] == "AF_003"
    assert sin_tipo.data["errors"][0]["field"] == "tipo_activo_fijo_id"

    sin_desc = api_client.post(
        URL, {"tipo_activo_fijo_id": tipo_activo.id}, format="json"
    )
    assert sin_desc.status_code == 400
    assert sin_desc.data["errors"][0]["field"] == "descripcion"

    ok = api_client.post(
        URL,
        {
            "descripcion": "Escritorio ejecutivo",
            "tipo_activo_fijo_id": tipo_activo.id,
        },
        format="json",
    )
    assert ok.status_code == 201
    data = ok.data["data"]
    assert data["codigo"] == "AF000001"
    assert data["descripcion"] == "Escritorio ejecutivo"
    assert data["tipo_activo_fijo"] == tipo_activo.id
    assert data["regla_depreciacion"] == tipo_activo.id
    assert data["vida_util"] == 120
    assert data["activo"] is True


@pytest.mark.django_db
def test_no_permite_tipo_inactivo_al_crear(api_client, admin, tipo_inactivo):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        {
            "descripcion": "Algo",
            "tipo_activo_fijo_id": tipo_inactivo.id,
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "AF_005"


@pytest.mark.django_db
def test_codigo_autogenerado_secuencial(api_client, admin, tipo_activo):
    api_client.force_authenticate(user=admin)
    for i in range(2):
        resp = api_client.post(
            URL,
            {
                "descripcion": f"Activo {i}",
                "tipo_activo_fijo_id": tipo_activo.id,
            },
            format="json",
        )
        assert resp.status_code == 201
    codigos = list(
        ActivoFijo.objects.order_by("codigo").values_list("codigo", flat=True)
    )
    assert codigos == ["AF000001", "AF000002"]


@pytest.mark.django_db
def test_listar_filtro_tipo_y_activo(api_client, admin, tipo_activo, tipo_inactivo):
    api_client.force_authenticate(user=admin)
    otro = ReglaDepreciacionActivoFijoFactory(
        codigo="COMP",
        descripcion="Equipo de computación",
        vida_util_meses=60,
        coeficiente_anual="20.000000",
        activo=True,
    )
    a1 = ActivoFijoService.adicionar(
        admin,
        {"descripcion": "A1", "tipo_activo_fijo_id": tipo_activo.id},
    )
    a2 = ActivoFijoService.adicionar(
        admin,
        {"descripcion": "A2", "tipo_activo_fijo_id": otro.id},
    )
    ActivoFijoService.inactivar(admin, a2)

    by_tipo = api_client.get(URL, {"tipo_activo_fijo_id": tipo_activo.id})
    assert by_tipo.status_code == 200
    assert [x["id"] for x in by_tipo.data["data"]] == [a1.id]

    activos = api_client.get(URL, {"activo": "true"})
    assert [x["id"] for x in activos.data["data"]] == [a1.id]

    seleccionables = api_client.get(URL, {"solo_seleccionables": "true"})
    assert [x["id"] for x in seleccionables.data["data"]] == [a1.id]


@pytest.mark.django_db
def test_editar_no_cambia_a_tipo_inactivo(
    api_client, admin, tipo_activo, tipo_inactivo
):
    api_client.force_authenticate(user=admin)
    creado = ActivoFijoService.adicionar(
        admin,
        {"descripcion": "PC", "tipo_activo_fijo_id": tipo_activo.id, "vida_util": 36},
    )
    resp = api_client.put(
        f"{URL}{creado.id}/",
        {
            "descripcion": "PC actualizado",
            "tipo_activo_fijo_id": tipo_inactivo.id,
            "vida_util": 36,
            "activo": True,
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["code"] == "AF_005"


@pytest.mark.django_db
def test_inactivar_y_eliminar(api_client, admin, tipo_activo, monkeypatch):
    api_client.force_authenticate(user=admin)
    registro = ActivoFijoService.adicionar(
        admin,
        {"descripcion": "Borrable", "tipo_activo_fijo_id": tipo_activo.id},
    )

    inac = api_client.post(f"{URL}{registro.id}/inactivar/")
    assert inac.status_code == 200
    assert inac.data["data"]["activo"] is False

    deleted = api_client.delete(f"{URL}{registro.id}/")
    assert deleted.status_code == 200
    assert not ActivoFijo.objects.filter(pk=registro.id).exists()

    otro = ActivoFijoService.adicionar(
        admin,
        {"descripcion": "Con compra", "tipo_activo_fijo_id": tipo_activo.id},
    )
    monkeypatch.setattr(
        ActivoFijoService, "tiene_movimientos_compra", lambda activo: True
    )
    blocked = api_client.delete(f"{URL}{otro.id}/")
    assert blocked.status_code == 400
    assert blocked.data["errors"][0]["code"] == "AF_006"


@pytest.mark.django_db
def test_imprimir_pdf_maestro(api_client, admin, tipo_activo):
    api_client.force_authenticate(user=admin)
    ActivoFijoService.adicionar(
        admin,
        {"descripcion": "Para PDF", "tipo_activo_fijo_id": tipo_activo.id},
    )
    response = api_client.get(f"{URL}imprimir/")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/pdf")
