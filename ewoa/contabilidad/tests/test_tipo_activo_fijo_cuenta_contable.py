"""Pruebas API — tipos de activo fijo / cuentas contables (HU-AF-05)."""

import pytest

from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    ReglaDepreciacionActivoFijoFactory,
    TipoActivoFijoCuentaContableFactory,
)

URL = "/api/contabilidad/tipo-activo-fijo-cuenta-contable/"


@pytest.fixture
def tipo_activo():
    return ReglaDepreciacionActivoFijoFactory(
        codigo="MUEB",
        descripcion="Muebles y enseres",
        activo=True,
    )


@pytest.fixture
def cuenta_activo():
    return PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="152405",
        activo=True,
    )


@pytest.fixture
def cuenta_iva():
    return PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="240802",
        activo=True,
    )


@pytest.mark.django_db
def test_crear_listar_actualizar_eliminar(
    api_client, admin, tipo_activo, cuenta_activo, cuenta_iva
):
    api_client.force_authenticate(user=admin)
    payload = {
        "tipo_activo_fijo": tipo_activo.id,
        "cuenta_contable_activo": cuenta_activo.id,
        "cuenta_contable_iva": cuenta_iva.id,
    }
    crear = api_client.post(URL, payload, format="json")
    assert crear.status_code == 201, crear.data
    registro_id = crear.data["data"]["id"]
    assert crear.data["data"]["tipo_activo_fijo"] == tipo_activo.id
    assert crear.data["data"]["cuenta_contable_activo"] == cuenta_activo.id

    listado = api_client.get(URL)
    assert listado.status_code == 200
    assert any(r["id"] == registro_id for r in listado.data["data"])

    otra_iva = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="240899",
        activo=True,
    )
    actualizar = api_client.put(
        f"{URL}{registro_id}/",
        {"cuenta_contable_iva": otra_iva.id},
        format="json",
    )
    assert actualizar.status_code == 200, actualizar.data
    assert actualizar.data["data"]["cuenta_contable_iva"] == otra_iva.id

    duplicado = api_client.post(URL, payload, format="json")
    assert duplicado.status_code == 400
    assert duplicado.data["errors"][0]["code"] == "TAFPUC_002"

    eliminar = api_client.delete(f"{URL}{registro_id}/")
    assert eliminar.status_code == 200


@pytest.mark.django_db
def test_filtro_por_tipo(api_client, admin, tipo_activo, cuenta_activo, cuenta_iva):
    api_client.force_authenticate(user=admin)
    TipoActivoFijoCuentaContableFactory(
        tipo_activo_fijo=tipo_activo,
        cuenta_contable_activo=cuenta_activo,
        cuenta_contable_iva=cuenta_iva,
    )
    otro = ReglaDepreciacionActivoFijoFactory(codigo="VEHI", activo=True)
    TipoActivoFijoCuentaContableFactory(tipo_activo_fijo=otro)

    filtrado = api_client.get(URL, {"tipo_activo_fijo": tipo_activo.id})
    assert filtrado.status_code == 200
    assert len(filtrado.data["data"]) == 1
    assert filtrado.data["data"][0]["tipo_activo_fijo"] == tipo_activo.id


@pytest.mark.django_db
def test_tipo_inactivo_rechazado(api_client, admin, cuenta_activo, cuenta_iva):
    api_client.force_authenticate(user=admin)
    tipo = ReglaDepreciacionActivoFijoFactory(codigo="INAC", activo=False)
    resp = api_client.post(
        URL,
        {
            "tipo_activo_fijo": tipo.id,
            "cuenta_contable_activo": cuenta_activo.id,
            "cuenta_contable_iva": cuenta_iva.id,
        },
        format="json",
    )
    assert resp.status_code == 400
    assert resp.data["errors"][0]["code"] == "TAFPUC_008"
