import pytest

from ewoa.contabilidad.errors.errores_tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContableNoEncontradaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.services.tipo_inventario_retencion_cuenta_contable_service import (
    _resolver_clase_documento,
)
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoInventarioRetencionCuentaContableFactory,
)
from ewoa.contabilidad.tests.tipo_inventario_retencion_helpers import (
    MENSAJE_OK,
    URL,
    create_payload,
    item_payload,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import GrupoFactory
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_retrieve_ok_por_clase_documento(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoInventarioRetencionCuentaContableFactory()
    response = api_client.get(f"{URL}{registro.clase_documento}/")
    assert response.status_code == 200
    assert response.data["message"] == MENSAJE_OK
    assert response.data["data"]["id"] == registro.clase_documento
    assert len(response.data["data"]["grupos_producto"]) == 1


@pytest.mark.django_db
def test_list_ok_agrupado(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoInventarioRetencionCuentaContableFactory()
    response = api_client.get(URL)
    assert response.status_code == 200
    assert response.data["message"] == MENSAJE_OK
    assert isinstance(response.data["data"], list)
    assert "grupos_producto" in response.data["data"][0]


@pytest.mark.django_db
def test_retrieve_no_encontrado(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}999999/")
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TINVRETE_003"


@pytest.mark.django_db
def test_resolver_clase_no_usa_pk_de_fila():
    """Aunque exista fila con pk=5, el id URL 5 no es clase válida de retención."""
    registro = TipoInventarioRetencionCuentaContableFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )
    TipoInventarioRetencionCuentaContable.objects.filter(pk=registro.pk).delete()
    # Insertar con pk fijo fuera de {1,4,7} pero clase FV=1.
    registro.pk = 5
    registro.save()
    assert TipoInventarioRetencionCuentaContable.objects.filter(pk=5).exists()
    with pytest.raises(TipoInventarioRetencionCuentaContableNoEncontradaError):
        _resolver_clase_documento(5)
    assert _resolver_clase_documento(1) == 1


@pytest.mark.django_db
def test_list_sin_permiso(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    response = api_client.get(URL)
    assert response.status_code == 403


@pytest.mark.django_db
def test_list_filtrado_por_grupo_producto(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo1 = GrupoFactory(activo=True)
    tipo2 = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    api_client.post(
        URL,
        create_payload(grupos_producto=[item_payload(tipo1.id, cuenta.id)]),
        format="json",
    )
    api_client.post(
        URL,
        create_payload(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            grupos_producto=[item_payload(tipo2.id, cuenta.id)],
        ),
        format="json",
    )
    response = api_client.get(URL, {"grupo_producto": tipo1.id})
    assert response.status_code == 200
    assert len(response.data["data"]) == 1
    assert response.data["data"][0]["grupos_producto"][0]["grupo_producto"] == tipo1.id


@pytest.mark.django_db
def test_list_rechaza_filtro_grupo_producto_invalido(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL, {"grupo_producto": "abc"})
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TINVRETE_006"
    assert response.data["errors"][0]["field"] == "grupo_producto"


@pytest.mark.django_db
def test_list_rechaza_filtro_clase_documento_invalido(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(URL, {"clase_documento": "xyz"})
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TINVRETE_006"
    assert response.data["errors"][0]["field"] == "clase_documento"


@pytest.mark.django_db
def test_list_rechaza_filtro_clase_documento_no_fc_fv(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(
        URL,
        {"clase_documento": TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA},
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TINVRETE_006"
    assert response.data["errors"][0]["field"] == "clase_documento"


@pytest.mark.django_db
def test_clases_documento_endpoint(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}clases-documento/")
    assert response.status_code == 200
    assert response.data["message"] == "Clases de documento"
    valores = {item["value"] for item in response.data["data"]}
    # DS hereda reglas de FC: no es parametrizable en este endpoint.
    assert valores == {
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    }
    assert TipoDocumentoConstants.CLASE_DOC_SOPORTE not in valores
