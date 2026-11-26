import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import FormaDePagoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/forma-pago-cuenta-contable/"


def _payload(**overrides):
    data = {
        "forma_pago": None,
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "cuenta_contable": None,
    }
    data.update(overrides)
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_create_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(descripcion="Efectivo", activo=True)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="111005",
        descripcion="Bancos",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    before = FormaPagoCuentaContable.objects.count()

    response = api_client.post(
        URL,
        _payload(forma_pago=forma.id, cuenta_contable=cuenta.id),
        format="json",
    )

    assert response.status_code == 201
    assert (
        response.data["message"]
        == "La cuenta contable se asoció correctamente a la forma de pago"
    )
    data = response.data["data"]
    assert data["forma_pago"] == forma.id
    assert data["forma_pago_desc"] == "Efectivo"
    assert data["clase_documento"] == TipoDocumentoConstants.CLASE_FACTURA_VENTA
    assert data["cuenta_contable"] == cuenta.id
    assert data["cuenta_contable_cuenta"] == "111005"
    assert data["clase_documento_naturaleza"] == "D"
    assert FormaPagoCuentaContable.objects.count() == before + 1


@pytest.mark.django_db
@pytest.mark.auditlog
def test_create_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = LogEntry.objects.get_for_model(FormaPagoCuentaContable).count()
    response = api_client.post(
        URL,
        _payload(forma_pago=forma.id, cuenta_contable=cuenta.id),
        format="json",
    )
    assert response.status_code == 201
    after = LogEntry.objects.get_for_model(FormaPagoCuentaContable).count()
    assert after == before + 1


@pytest.mark.parametrize(
    "campo",
    ["forma_pago", "clase_documento", "cuenta_contable"],
)
@pytest.mark.django_db
def test_create_rechaza_campo_requerido(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = _payload(forma_pago=forma.id, cuenta_contable=cuenta.id)
    del payload[campo]
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "FPPUC_004"
    assert response.data["errors"][0]["field"] == campo


@pytest.mark.django_db
def test_create_rechaza_forma_pago_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(forma_pago=999999, cuenta_contable=cuenta.id),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "FORPAG_003"


@pytest.mark.django_db
def test_create_rechaza_forma_pago_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=False)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(forma_pago=forma.id, cuenta_contable=cuenta.id),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "FORPAG_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    response = api_client.post(
        URL,
        _payload(forma_pago=forma.id, cuenta_contable=999999),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
    )
    response = api_client.post(
        URL,
        _payload(forma_pago=forma.id, cuenta_contable=cuenta.id),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_mayor(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    response = api_client.post(
        URL,
        _payload(forma_pago=forma.id, cuenta_contable=cuenta.id),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_020"


@pytest.mark.django_db
def test_create_rechaza_clase_documento_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(
            forma_pago=forma.id,
            cuenta_contable=cuenta.id,
            clase_documento=999,
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "FPPUC_006"


@pytest.mark.django_db
def test_create_rechaza_duplicado(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = _payload(forma_pago=forma.id, cuenta_contable=cuenta.id)
    assert api_client.post(URL, payload, format="json").status_code == 201
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "FPPUC_002"


@pytest.mark.django_db
def test_create_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(forma_pago=forma.id, cuenta_contable=cuenta.id),
        format="json",
    )
    assert response.status_code == 403
    assert _error_code(response) == "FPPUC_001"


@pytest.mark.django_db
def test_list_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["message"] == "Listado de cuentas contables por forma de pago"
    assert isinstance(response.data["data"], list)


@pytest.mark.django_db
def test_clases_documento_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}clases-documento/")
    assert response.status_code == 200
    assert any(
        item["value"] == TipoDocumentoConstants.CLASE_FACTURA_VENTA
        for item in response.data["data"]
    )
    valores = {item["value"] for item in response.data["data"]}
    assert TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA not in valores
    assert TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA not in valores
    assert TipoDocumentoConstants.CLASE_DOC_SOPORTE not in valores
    regla = response.data["regla_notas_forma_pago"]
    assert regla["nc_invierte_naturaleza"] is True
    assert regla["nd_repite_naturaleza"] is True
    assert "Nota Crédito" in regla["texto"]
    regla_ds = response.data["regla_documento_soporte"]
    assert regla_ds["parametrizable"] is False
    assert "Factura Compra" in regla_ds["aplica_mismas_reglas_que"]


@pytest.mark.django_db
def test_create_rechaza_clase_nota_credito(api_client, admin):
    api_client.force_authenticate(user=admin)
    forma = FormaDePagoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        {
            "forma_pago": forma.id,
            "clase_documento": TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            "cuenta_contable": cuenta.id,
        },
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "FPPUC_006"
