"""Pruebas — configuración tenant de conceptos exógena DIAN (ERP)."""

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaConceptoComprobanteExcluir,
    DianExogenaConceptoCuentaDevolucion,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)
from ewoa.contabilidad.tests.factories_dian_exogena import DianExogenaConceptoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/concepto/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_modificacion_tercero_y_aplica_cuantia_retorna_200(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory(aplica_cuantia_minima=False)
    tercero = TerceroFactory(activo=True)

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"tercero_presentacion": tercero.id, "aplica_cuantia_minima": True},
        format="json",
    )

    assert response.status_code == 200
    data = response.data["data"]
    assert data["tercero_presentacion"] == tercero.id
    assert data["aplica_cuantia_minima"] is True
    registro.refresh_from_db()
    assert registro.tercero_presentacion_id == tercero.id
    assert registro.aplica_cuantia_minima is True


@pytest.mark.django_db
def test_modificacion_solo_aplica_cuantia_conserva_tercero(api_client, admin):
    api_client.force_authenticate(user=admin)
    tercero = TerceroFactory(activo=True)
    registro = DianExogenaConceptoFactory(
        tercero_presentacion=tercero,
        aplica_cuantia_minima=False,
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"aplica_cuantia_minima": True},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["aplica_cuantia_minima"] is True
    assert response.data["data"]["tercero_presentacion"] == tercero.id


@pytest.mark.django_db
def test_modificacion_sin_permiso_exocon_001(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = DianExogenaConceptoFactory()

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"aplica_cuantia_minima": True},
        format="json",
    )

    assert response.status_code == 403
    assert _error_code(response) in ("EXOCON_001", "PERMISSION_DENIED")


@pytest.mark.django_db
def test_modificacion_id_inexistente_exocon_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.put(
        f"{URL}999999/", {"aplica_cuantia_minima": True}, format="json"
    )
    assert response.status_code == 404
    assert _error_code(response) == "EXOCON_003"


@pytest.mark.django_db
def test_modificacion_tercero_inexistente_ter_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"tercero_presentacion": 999999},
        format="json",
    )

    assert response.status_code == 404
    assert _error_code(response) == "TER_003"


@pytest.mark.django_db
def test_modificacion_tercero_inactivo_ter_007(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    tercero = TerceroFactory(activo=False)

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"tercero_presentacion": tercero.id},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "TER_007"


@pytest.mark.django_db
def test_modificacion_tipos_comprobantes_excluir(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    tipo_a = TipoComprobanteFactory(codigo="FV", activo=True)
    tipo_b = TipoComprobanteFactory(codigo="NC", activo=True)

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"tipos_comprobantes_excluir": [tipo_a.id, tipo_b.id]},
        format="json",
    )

    assert response.status_code == 200
    excluir = response.data["data"]["tipos_comprobantes_excluir"]
    assert len(excluir) == 2
    ids = {item["tipo_comprobante"] for item in excluir}
    assert ids == {tipo_a.id, tipo_b.id}
    assert (
        DianExogenaConceptoComprobanteExcluir.objects.filter(concepto=registro).count()
        == 2
    )


@pytest.mark.django_db
def test_modificacion_cuentas_devolucion(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="41750501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuentas_devolucion": [cuenta.id]},
        format="json",
    )

    assert response.status_code == 200
    devoluciones = response.data["data"]["cuentas_devolucion"]
    assert len(devoluciones) == 1
    assert devoluciones[0]["cuenta_contable"] == cuenta.id
    assert (
        DianExogenaConceptoCuentaDevolucion.objects.filter(concepto=registro).count()
        == 1
    )


@pytest.mark.django_db
def test_modificacion_lista_vacia_elimina_detalle(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    tipo = TipoComprobanteFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    DianExogenaConceptoComprobanteExcluir.objects.create(
        concepto=registro,
        tipo_comprobante=tipo,
    )
    DianExogenaConceptoCuentaDevolucion.objects.create(
        concepto=registro,
        cuenta_contable=cuenta,
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        {
            "tipos_comprobantes_excluir": [],
            "cuentas_devolucion": [],
        },
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["tipos_comprobantes_excluir"] == []
    assert response.data["data"]["cuentas_devolucion"] == []
    assert not DianExogenaConceptoComprobanteExcluir.objects.filter(
        concepto=registro
    ).exists()
    assert not DianExogenaConceptoCuentaDevolucion.objects.filter(
        concepto=registro
    ).exists()


@pytest.mark.django_db
def test_modificacion_sin_listas_conserva_detalle(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    tipo = TipoComprobanteFactory(activo=True)
    DianExogenaConceptoComprobanteExcluir.objects.create(
        concepto=registro,
        tipo_comprobante=tipo,
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"aplica_cuantia_minima": True},
        format="json",
    )

    assert response.status_code == 200
    assert len(response.data["data"]["tipos_comprobantes_excluir"]) == 1
    assert (
        DianExogenaConceptoComprobanteExcluir.objects.filter(concepto=registro).count()
        == 1
    )


@pytest.mark.django_db
def test_modificacion_reemplaza_tipos_comprobantes_excluir(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    tipo_viejo = TipoComprobanteFactory(codigo="AA", activo=True)
    tipo_nuevo = TipoComprobanteFactory(codigo="BB", activo=True)
    DianExogenaConceptoComprobanteExcluir.objects.create(
        concepto=registro,
        tipo_comprobante=tipo_viejo,
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"tipos_comprobantes_excluir": [tipo_nuevo.id]},
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["tipos_comprobantes_excluir"][0][
        "tipo_comprobante"
    ] == (tipo_nuevo.id)
    assert (
        DianExogenaConceptoComprobanteExcluir.objects.filter(concepto=registro).count()
        == 1
    )
    assert not DianExogenaConceptoComprobanteExcluir.objects.filter(
        concepto=registro,
        tipo_comprobante=tipo_viejo,
    ).exists()


@pytest.mark.django_db
def test_modificacion_tipo_comprobante_inexistente_tipcomp_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"tipos_comprobantes_excluir": [999999]},
        format="json",
    )

    assert response.status_code == 404
    assert _error_code(response) == "TIPCOMP_003"
    assert not DianExogenaConceptoComprobanteExcluir.objects.filter(
        concepto=registro
    ).exists()


@pytest.mark.django_db
def test_modificacion_tipo_comprobante_inactivo_tipcomp_007(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    tipo = TipoComprobanteFactory(activo=False)

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"tipos_comprobantes_excluir": [tipo.id]},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "TIPCOMP_007"
    assert not DianExogenaConceptoComprobanteExcluir.objects.filter(
        concepto=registro
    ).exists()


@pytest.mark.django_db
def test_modificacion_cuenta_devolucion_inexistente_puc_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuentas_devolucion": [999999]},
        format="json",
    )

    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"
    assert not DianExogenaConceptoCuentaDevolucion.objects.filter(
        concepto=registro
    ).exists()


@pytest.mark.django_db
def test_modificacion_cuenta_devolucion_inactiva_puc_007(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaConceptoFactory()
    cuenta = PlanDeCuentasFactory(activo=False)

    response = api_client.put(
        f"{URL}{registro.id}/",
        {"cuentas_devolucion": [cuenta.id]},
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"
    assert not DianExogenaConceptoCuentaDevolucion.objects.filter(
        concepto=registro
    ).exists()
