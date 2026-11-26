import pytest

from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.tests.factories import (
    ConceptoRetencionFactory,
    PlanDeCuentasFactory,
    TipoInventarioRetencionCuentaContableFactory,
)
from ewoa.contabilidad.tests.tipo_inventario_retencion_helpers import URL, item_payload
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import GrupoFactory


@pytest.mark.django_db
def test_patch_no_soportado(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoInventarioRetencionCuentaContableFactory()
    response = api_client.patch(
        f"{URL}{registro.clase_documento}/",
        {"grupos_producto": []},
        format="json",
    )
    assert response.status_code == 405
    assert response.data["errors"][0]["code"] == "TINVRETE_006"


@pytest.mark.django_db
def test_update_rechaza_cambio_clase_documento(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoInventarioRetencionCuentaContableFactory()
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    response = api_client.put(
        f"{URL}{registro.clase_documento}/",
        {
            "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            "grupos_producto": [item_payload(registro.grupo_id, cuenta.id)],
        },
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TINVRETE_006"


@pytest.mark.django_db
def test_list_rechaza_filtro_tipo_inventario_invalido(api_client, admin):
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
def test_clases_documento_endpoint(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.get(f"{URL}clases-documento/")
    assert response.status_code == 200
    assert response.data["message"] == "Clases de documento"
    valores = {item["value"] for item in response.data["data"]}
    assert valores == {
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    }
    assert TipoDocumentoConstants.CLASE_DOC_SOPORTE not in valores
    assert TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA not in valores
    assert TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA not in valores
    regla = response.data["regla_notas_retencion"]
    assert regla["nc_invierte_naturaleza"] is True
    assert regla["nd_repite_naturaleza"] is True
    assert "Nota Crédito" in regla["texto"]
    regla_ds = response.data["regla_documento_soporte"]
    assert regla_ds["parametrizable"] is False
    assert regla_ds["aplica_mismas_reglas_que"] == "Factura Compra"
    assert "Documento Soporte" in regla_ds["texto"]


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
def test_delete_en_uso_servicio(monkeypatch, api_client, admin):
    from ewoa.common.services.delete_all_service import DeleteAllService

    registro = TipoInventarioRetencionCuentaContableFactory()
    monkeypatch.setattr(
        DeleteAllService,
        "get_records_in_use",
        lambda _model: {registro.pk},
    )
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}{registro.clase_documento}/")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TINVRETE_005"


@pytest.mark.django_db
def test_update_elimina_tipo_no_enviado(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo1 = GrupoFactory(activo=True)
    tipo2 = GrupoFactory(activo=True)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True)
    clase = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    TipoInventarioRetencionCuentaContableFactory(
        grupo=tipo1,
        clase_documento=clase,
    )
    TipoInventarioRetencionCuentaContableFactory(
        grupo=tipo2,
        clase_documento=clase,
    )

    response = api_client.put(
        f"{URL}{clase}/",
        {"grupos_producto": [item_payload(tipo2.id, cuenta.id)]},
        format="json",
    )

    assert response.status_code == 200
    assert len(response.data["data"]["grupos_producto"]) == 1
    assert response.data["data"]["grupos_producto"][0]["grupo_producto"] == tipo2.id


@pytest.mark.django_db
def test_update_concepto_y_cuentas(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = GrupoFactory(activo=True)
    clase = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    cuenta_vieja = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True
    )
    cuenta_nueva = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE, activo=True
    )
    concepto_nuevo = ConceptoRetencionFactory()
    TipoInventarioRetencionCuentaContableFactory(
        grupo=tipo,
        clase_documento=clase,
        cuenta_retefuente_declarante=cuenta_vieja,
        cuenta_retefuente_no_declarante=cuenta_vieja,
        cuenta_reteica_declarante=cuenta_vieja,
        cuenta_reteica_no_declarante=cuenta_vieja,
    )

    response = api_client.put(
        f"{URL}{clase}/",
        {
            "grupos_producto": [
                item_payload(tipo.id, cuenta_nueva.id, concepto_id=concepto_nuevo.id)
            ]
        },
        format="json",
    )

    assert response.status_code == 200, response.data
    item = response.data["data"]["grupos_producto"][0]
    assert item["concepto_retencion"] == concepto_nuevo.id
    assert item["cuenta_retefuente_declarante"] == cuenta_nueva.id
    assert item["cuenta_retefuente_no_declarante"] == cuenta_nueva.id
    assert item["cuenta_reteica_declarante"] == cuenta_nueva.id
    assert item["cuenta_reteica_no_declarante"] == cuenta_nueva.id

    registro = TipoInventarioRetencionCuentaContable.objects.get(
        clase_documento=clase, grupo=tipo
    )
    assert registro.concepto_retencion_id == concepto_nuevo.id
    assert registro.cuenta_retefuente_no_declarante_id == cuenta_nueva.id
