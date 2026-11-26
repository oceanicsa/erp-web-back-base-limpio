import pytest

from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.tests.factories import (
    ConceptoRetencionFactory,
    PlanDeCuentasFactory,
)
from ewoa.contabilidad.tests.tipo_inventario_retencion_helpers import (
    MENSAJE_OK,
    URL,
    create_payload,
    cuentas_payload,
    error_code,
    item_payload,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import GrupoFactory
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_create_ok_compra(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(descripcion="Alimentos", activo=True)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="236501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    before = TipoInventarioRetencionCuentaContable.objects.count()

    response = api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(tipo.id, cuenta.id)]),
        format="json",
    )

    assert response.status_code == 201
    assert response.data["message"] == MENSAJE_OK
    data = response.data["data"]
    assert data["id"] == TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    assert data["clase_documento"] == TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    assert len(data["grupos_producto"]) == 1
    item = data["grupos_producto"][0]
    assert item["grupo_producto"] == tipo.id
    assert item["grupo_producto_desc"] == "Alimentos"
    assert item["concepto_retencion"] is not None
    assert item["pct_declarante"] is not None
    assert item["pct_no_declarante"] is not None
    assert item["cuenta_retefuente_declarante"] == cuenta.id
    assert item["cuenta_retefuente_no_declarante"] == cuenta.id
    assert item["cuenta_reteica_declarante"] == cuenta.id
    assert item["cuenta_reteica_no_declarante"] == cuenta.id
    assert TipoInventarioRetencionCuentaContable.objects.count() == before + 1


@pytest.mark.django_db
def test_create_ok_sin_concepto_retencion(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = create_payload(
        grupos_producto=[
            {
                "grupo_producto": tipo.id,
                "concepto_retencion": None,
                **cuentas_payload(cuenta.id),
            }
        ]
    )
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 201, response.data
    item = response.data["data"]["grupos_producto"][0]
    assert item["concepto_retencion"] is None


@pytest.mark.django_db
def test_create_ok_solo_concepto_sin_cuentas(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    concepto = ConceptoRetencionFactory()
    response = api_client.post(
        URL,
        create_payload(
            grupos_producto=[
                {
                    "grupo_producto": tipo.id,
                    "concepto_retencion": concepto.id,
                    "cuenta_retefuente_declarante": None,
                    "cuenta_retefuente_no_declarante": None,
                    "cuenta_reteica_declarante": None,
                    "cuenta_reteica_no_declarante": None,
                }
            ]
        ),
        format="json",
    )
    assert response.status_code == 201, response.data
    item = response.data["data"]["grupos_producto"][0]
    assert item["concepto_retencion"] == concepto.id
    assert item["cuenta_retefuente_declarante"] is None


@pytest.mark.django_db
def test_create_ok_venta(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.post(
        URL,
        create_payload(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            grupos_producto=[item_payload(tipo.id, cuenta.id)],
        ),
        format="json",
    )

    assert response.status_code == 201
    item = response.data["data"]["grupos_producto"][0]
    assert item["cuenta_retefuente_declarante"] == cuenta.id
    assert item["cuenta_reteica_declarante"] == cuenta.id
    assert item["cuenta_reteica_no_declarante"] == cuenta.id


@pytest.mark.django_db
def test_create_varios_grupos_producto(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo1 = GrupoFactory(activo=True)
    tipo2 = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.post(
        URL,
        create_payload(
            grupos_producto=[
                item_payload(tipo1.id, cuenta.id),
                item_payload(tipo2.id, cuenta.id),
            ]
        ),
        format="json",
    )

    assert response.status_code == 201
    assert len(response.data["data"]["grupos_producto"]) == 2
    assert TipoInventarioRetencionCuentaContable.objects.count() == 2


@pytest.mark.django_db
def test_create_reemplaza_grupo_existente(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo1 = GrupoFactory(activo=True)
    tipo2 = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    clase = TipoDocumentoConstants.CLASE_FACTURA_COMPRA

    api_client.post(
        URL,
        create_payload(
            clase_documento=clase,
            grupos_producto=[item_payload(tipo1.id, cuenta.id)],
        ),
        format="json",
    )
    response = api_client.post(
        URL,
        create_payload(
            clase_documento=clase,
            grupos_producto=[item_payload(tipo2.id, cuenta.id)],
        ),
        format="json",
    )

    assert response.status_code == 201
    assert (
        TipoInventarioRetencionCuentaContable.objects.filter(
            clase_documento=clase
        ).count()
        == 1
    )
    assert response.data["data"]["grupos_producto"][0]["grupo_producto"] == tipo2.id


@pytest.mark.django_db
@pytest.mark.parametrize(
    "campo",
    ["clase_documento", "grupos_producto"],
)
def test_create_rechaza_campo_requerido(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    payload = create_payload(grupos_producto=[item_payload(tipo.id, cuenta.id)])
    payload.pop(campo)
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert error_code(response) == "TINVRETE_004"


@pytest.mark.django_db
def test_create_rechaza_tipo_inventario_repetido(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        create_payload(
            grupos_producto=[
                item_payload(tipo.id, cuenta.id),
                item_payload(tipo.id, cuenta.id),
            ]
        ),
        format="json",
    )
    assert response.status_code == 400
    assert error_code(response) == "TINVRETE_006"


@pytest.mark.django_db
def test_create_rechaza_tipo_inventario_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(999999, cuenta.id)]),
        format="json",
    )
    assert response.status_code == 404
    assert error_code(response) == "GRUPO_003"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    response = api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(tipo.id, 999999)]),
        format="json",
    )
    assert response.status_code == 404
    assert error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_create_rechaza_tipo_inventario_inactivo(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=False)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(tipo.id, cuenta.id)]),
        format="json",
    )
    assert response.status_code == 400
    assert error_code(response) == "GRUPO_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=False)
    response = api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(tipo.id, cuenta.id)]),
        format="json",
    )
    assert response.status_code == 400
    assert error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_create_rechaza_cuenta_no_movimiento(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.MAYOR, activo=True)
    response = api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(tipo.id, cuenta.id)]),
        format="json",
    )
    assert response.status_code == 400
    assert error_code(response) == "PUC_020"


@pytest.mark.django_db
def test_create_rechaza_clase_documento_no_fc_fv(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        create_payload(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            grupos_producto=[item_payload(tipo.id, cuenta.id)],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert error_code(response) == "TINVRETE_006"


@pytest.mark.django_db
def test_create_rechaza_clase_documento_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        create_payload(
            clase_documento=999,
            grupos_producto=[item_payload(tipo.id, cuenta.id)],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert error_code(response) == "TINVRETE_006"


@pytest.mark.django_db
def test_create_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    tipo = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(tipo.id, cuenta.id)]),
        format="json",
    )
    assert response.status_code == 403
    assert error_code(response) == "TINVRETE_001"
