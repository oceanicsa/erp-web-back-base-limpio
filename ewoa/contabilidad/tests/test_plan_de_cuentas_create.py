import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory

URL = "/api/contabilidad/plan-de-cuentas/"


def _payload(**overrides):
    data = {
        "cuenta_contable": "1",
        "descripcion": "Activos",
        "tipo_cuenta": TipoCuentaChoices.MAYOR,
        "naturaleza": NaturalezaChoices.DEBITO,
        "requiere_nit": False,
        "requiere_centro_costo": False,
        "cuenta_padre_id": None,
    }
    data.update(overrides)
    return data


def _tipo_cuenta_por_codigo(codigo: str) -> str:
    if len(codigo) <= 4:
        return TipoCuentaChoices.MAYOR
    return TipoCuentaChoices.DETALLE


@pytest.mark.django_db
def test_create_nivel_1_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(), format="json")
    assert response.status_code == 201
    assert response.data["message"] == "Cuenta Contable registrada exitosamente"
    assert response.data["data"]["cuenta_contable"] == "1"
    assert response.data["data"]["activo"] is True


@pytest.mark.django_db
@pytest.mark.parametrize(
    "codigo,padre_codigo",
    [
        ("11", "1"),
        ("1105", "11"),
        ("110505", "1105"),
        ("11050501", "110505"),
    ],
)
def test_create_hija_por_nivel_ok(api_client, admin, codigo, padre_codigo):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(
        cuenta_contable=padre_codigo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable=codigo,
            descripcion=f"Cuenta {codigo}",
            tipo_cuenta=_tipo_cuenta_por_codigo(codigo),
            cuenta_padre_id=padre.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["cuenta_padre_id"] == padre.id


@pytest.mark.django_db
def test_create_siempre_activo_sin_campo_activo_en_api(api_client, admin):
    """Create no expone activo: las cuentas nuevas se crean siempre activas en el servicio."""
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(), format="json")
    assert response.status_code == 201
    assert response.data["data"]["activo"] is True


@pytest.mark.django_db
def test_create_incluye_timestamps(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(), format="json")
    assert response.status_code == 201
    assert response.data["data"]["id"] is not None
    assert response.data["data"]["created_at"]
    assert response.data["data"]["updated_at"]


@pytest.mark.django_db
@pytest.mark.auditlog
def test_create_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    before = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    response = api_client.post(URL, _payload(), format="json")
    assert response.status_code == 201
    after = LogEntry.objects.get_for_model(PlanDeCuentas).count()
    assert after == before + 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    "campo",
    [
        "cuenta_contable",
        "descripcion",
        "tipo_cuenta",
        "naturaleza",
        "requiere_nit",
        "requiere_centro_costo",
    ],
)
def test_create_campos_requeridos(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    payload = _payload()
    payload.pop(campo)
    before = PlanDeCuentas.objects.count()
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert PlanDeCuentas.objects.count() == before


@pytest.mark.django_db
def test_create_rechaza_cuenta_contable_mayor_30(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(cuenta_contable="1" * 31), format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_create_rechaza_descripcion_mayor_250(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(descripcion="x" * 251), format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_create_rechaza_tipo_cuenta_invalido(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(tipo_cuenta="X"), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"


@pytest.mark.django_db
def test_create_rechaza_naturaleza_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(naturaleza="X"), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"


@pytest.mark.django_db
def test_create_rechaza_cuenta_no_numerica(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(cuenta_contable="11A"), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"


@pytest.mark.django_db
def test_create_rechaza_longitud_jerarquica_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(cuenta_contable="111"), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"


@pytest.mark.django_db
def test_create_rechaza_unicidad(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(cuenta_contable="1")
    response = api_client.post(URL, _payload(cuenta_contable="1"), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_002"


@pytest.mark.django_db
def test_create_rechaza_padre_no_corresponde_nivel(api_client, admin):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(
        cuenta_contable="12", tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    response = api_client.post(
        URL,
        _payload(cuenta_contable="1105", cuenta_padre_id=padre.id),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"


@pytest.mark.django_db
def test_create_rechaza_hija_sobre_padre_detalle(api_client, admin):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(
        cuenta_contable="11", tipo_cuenta=TipoCuentaChoices.DETALLE
    )
    response = api_client.post(
        URL,
        _payload(cuenta_contable="1105", cuenta_padre_id=padre.id),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"


@pytest.mark.django_db
def test_create_rechaza_padre_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(cuenta_contable="11", cuenta_padre_id=999999),
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize(
    "codigo,padre_codigo",
    [
        ("11", "1"),
        ("1105", "11"),
        ("110505", "1105"),
        ("11050501", "110505"),
    ],
)
def test_create_sin_cuenta_padre_id_resuelve_automaticamente(
    api_client, admin, codigo, padre_codigo
):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(
        cuenta_contable=padre_codigo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    payload = _payload(
        cuenta_contable=codigo,
        descripcion=f"Cuenta {codigo}",
        tipo_cuenta=_tipo_cuenta_por_codigo(codigo),
    )
    payload.pop("cuenta_padre_id", None)
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 201
    assert response.data["data"]["cuenta_padre_id"] == padre.id


@pytest.mark.django_db
def test_create_rechaza_si_cuenta_padre_no_existe(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(cuenta_contable="11", cuenta_padre_id=None),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert "cuenta padre" in response.data["errors"][0]["message"].lower()


@pytest.mark.django_db
@pytest.mark.parametrize("campo", ["requiere_nit", "requiere_centro_costo"])
def test_create_rechaza_nit_o_centro_costo_en_cuenta_mayor(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(**{campo: True}),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert response.data["errors"][0]["field"] == campo


@pytest.mark.django_db
def test_create_rechaza_padre_inactivo(api_client, admin):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(cuenta_contable="1", activo=False)
    response = api_client.post(
        URL,
        _payload(cuenta_contable="11", cuenta_padre_id=padre.id),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert "crear cuentas hijas" in response.data["errors"][0]["message"].lower()
