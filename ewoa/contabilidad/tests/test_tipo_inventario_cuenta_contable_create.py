import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    TipoInventarioCuentaContable,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import DianTarifaIncFactory, DianTarifaIvaFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/tipo-inventario-cuenta-contable/"


def _payload(*, auto_puente_fv: bool = True, **overrides):
    data = {
        "tipo_inventario": None,
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "cuenta_contable_proceso": None,
        "tarifas_iva": [],
        "tarifas_inc": [],
    }
    data.update(overrides)
    if (
        auto_puente_fv
        and data.get("clase_documento") == TipoDocumentoConstants.CLASE_FACTURA_VENTA
        and "cuenta_contable_devoluciones_descuentos" not in overrides
    ):
        data["cuenta_contable_devoluciones_descuentos"] = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=True,
        ).id
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_create_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(descripcion="Alimentos", activo=True)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="413501",
        descripcion="Ventas",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    tarifa_iva = DianTarifaIvaFactory(descripcion="IVA 19%", activo=True)
    cuenta_iva = PlanDeCuentasFactory(
        cuenta_contable="240801",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_iva_proceso = PlanDeCuentasFactory(
        cuenta_contable="240802",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_iva_inventario = PlanDeCuentasFactory(
        cuenta_contable="143501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_iva_costo = PlanDeCuentasFactory(
        cuenta_contable="613501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    before = TipoInventarioCuentaContable.objects.count()

    response = api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo.id,
            cuenta_contable_proceso=cuenta.id,
            tarifas_iva=[
                {
                    "tarifa_iva": tarifa_iva.id,
                    "cuenta_contable_iva": cuenta_iva.id,
                    "cuenta_contable_proceso": cuenta_iva_proceso.id,
                    "cuenta_contable_inventario": cuenta_iva_inventario.id,
                    "cuenta_contable_costo": cuenta_iva_costo.id,
                }
            ],
        ),
        format="json",
    )

    assert response.status_code == 201
    assert (
        response.data["message"] == "La configuración contable se guardó correctamente"
    )
    data = response.data["data"]
    assert data["tipo_inventario"] == tipo.id
    assert data["tipo_inventario_desc"] == "Alimentos"
    assert data["cuenta_contable_proceso"] == cuenta.id
    assert len(data["tarifas_iva"]) == 1
    assert data["tarifas_iva"][0]["cuenta_contable_iva"] == cuenta_iva.id
    assert (
        data["tarifas_iva"][0]["cuenta_contable_inventario"] == cuenta_iva_inventario.id
    )
    assert data["tarifas_iva"][0]["cuenta_contable_costo"] == cuenta_iva_costo.id
    assert TipoInventarioCuentaContable.objects.count() == before + 1


@pytest.mark.django_db
@pytest.mark.auditlog
def test_create_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = LogEntry.objects.get_for_model(TipoInventarioCuentaContable).count()
    response = api_client.post(
        URL,
        _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=cuenta.id),
        format="json",
    )
    assert response.status_code == 201
    after = LogEntry.objects.get_for_model(TipoInventarioCuentaContable).count()
    assert after == before + 1


@pytest.mark.parametrize(
    "campo",
    [
        "tipo_inventario",
        "clase_documento",
        "cuenta_contable_proceso",
    ],
)
@pytest.mark.django_db
def test_create_rechaza_campo_requerido(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=cuenta.id)
    del payload[campo]
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "TINVPUC_004"
    assert response.data["errors"][0]["field"] == campo


@pytest.mark.django_db
def test_create_fv_sin_puente_devoluciones_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    before = TipoInventarioCuentaContable.objects.count()
    response = api_client.post(
        URL,
        _payload(
            auto_puente_fv=False,
            tipo_inventario=tipo.id,
            cuenta_contable_proceso=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["cuenta_contable_devoluciones_descuentos"] is None
    assert response.data["data"]["cuenta_contable_descuentos"] is None
    assert TipoInventarioCuentaContable.objects.count() == before + 1


@pytest.mark.django_db
def test_create_rechaza_tipo_inventario_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_inventario=999999, cuenta_contable_proceso=cuenta.id),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "TIPINV_003"


@pytest.mark.django_db
def test_create_rechaza_tipo_inventario_inactivo(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=False)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=cuenta.id),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "TIPINV_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=999999),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
    )
    response = api_client.post(
        URL,
        _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=cuenta.id),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_mayor(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    response = api_client.post(
        URL,
        _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=cuenta.id),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_020"


@pytest.mark.django_db
def test_create_rechaza_clase_documento_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo.id,
            cuenta_contable_proceso=cuenta.id,
            clase_documento=999,
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "TINVPUC_006"


@pytest.mark.django_db
def test_create_rechaza_duplicado(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=cuenta.id)
    assert api_client.post(URL, payload, format="json").status_code == 201
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "TINVPUC_002"


@pytest.mark.django_db
def test_create_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(tipo_inventario=tipo.id, cuenta_contable_proceso=cuenta.id),
        format="json",
    )
    assert response.status_code == 403
    assert _error_code(response) == "TINVPUC_001"


@pytest.mark.django_db
def test_create_rechaza_tarifa_iva_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo.id,
            cuenta_contable_proceso=cuenta.id,
            tarifas_iva=[
                {
                    "tarifa_iva": 999999,
                    "cuenta_contable_iva": cuenta.id,
                    "cuenta_contable_proceso": cuenta.id,
                    "cuenta_contable_inventario": cuenta.id,
                    "cuenta_contable_costo": cuenta.id,
                }
            ],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "TARIVA_003"


@pytest.mark.django_db
def test_create_rechaza_tarifa_inc_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo.id,
            cuenta_contable_proceso=cuenta.id,
            tarifas_inc=[{"tarifa_inc": 999999, "cuenta_contable": cuenta.id}],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "TARINC_003"


@pytest.mark.django_db
def test_list_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL)
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Listado de cuentas contables por tipo de inventario"
    )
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
    assert TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA not in valores
    assert TipoDocumentoConstants.CLASE_DOC_SOPORTE not in valores
    regla = response.data["regla_notas_tipo_inventario"]
    assert regla["nc_invierte_naturaleza"] is True
    assert regla["nd_repite_naturaleza"] is True
    assert regla["ingreso_usa_puente_devoluciones_descuentos"] is True
    assert "Devoluciones" in regla["texto"]
    regla_ds = response.data["regla_documento_soporte"]
    assert regla_ds["parametrizable"] is False
    assert regla_ds["hereda_cuenta_de"] == "Factura Compra"


@pytest.mark.django_db
def test_create_rechaza_clase_nota_credito(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo.id,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cuenta_contable_proceso=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "TINVPUC_006"


@pytest.mark.django_db
def test_create_con_cuenta_devoluciones_descuentos_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoDeInventarioFactory(descripcion="Alimentos puente", activo=True)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="413501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    puente = PlanDeCuentasFactory(
        cuenta_contable="41750101",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    response = api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo.id,
            cuenta_contable_proceso=cuenta.id,
            cuenta_contable_devoluciones_descuentos=puente.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["cuenta_contable_devoluciones_descuentos"] == puente.id


@pytest.mark.django_db
def test_list_filtrado_por_tipo_inventario(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo1 = TipoDeInventarioFactory(activo=True)
    tipo2 = TipoDeInventarioFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo1.id,
            cuenta_contable_proceso=cuenta.id,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        ),
        format="json",
    )
    api_client.post(
        URL,
        _payload(
            tipo_inventario=tipo2.id,
            cuenta_contable_proceso=cuenta.id,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        ),
        format="json",
    )
    response = api_client.get(URL, {"tipo_inventario": tipo1.id})
    assert response.status_code == 200
    assert len(response.data["data"]) == 1
    assert response.data["data"][0]["tipo_inventario"] == tipo1.id
