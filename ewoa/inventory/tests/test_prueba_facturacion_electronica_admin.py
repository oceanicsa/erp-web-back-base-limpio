"""Prueba FE admin: validaciones endpoint interno."""

from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from ewoa.core.middleware import (
    _thread_locals,
    get_current_db_name,
    is_force_default_db_request,
)
from ewoa.inventory.models.documentos import EstadoEnvioChoices
from ewoa.inventory.services.prueba_facturacion_electronica_admin_service import (
    EMPRESA_PRUEBA_ID,
    PruebaFacturacionElectronicaAdminError,
    PruebaFacturacionElectronicaAdminService,
    _tenant_operacion_context,
)

TOKEN = "test-admin-service-token"


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
def test_endpoint_rechaza_empresa_distinta_a_prueba():
    client = APIClient()
    response = client.post(
        f"/api/internal/empresas/99/prueba-facturacion-electronica/",
        {},
        format="json",
        HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
    )
    assert response.status_code == 400
    assert response.data.get("etapa") == "validacion_empresa"


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
def test_endpoint_requiere_token():
    client = APIClient()
    response = client.post(
        f"/api/internal/empresas/{EMPRESA_PRUEBA_ID}/prueba-facturacion-electronica/",
        {},
        format="json",
    )
    assert response.status_code == 403


def test_servicio_rechaza_empresa_invalida():
    with pytest.raises(PruebaFacturacionElectronicaAdminError) as exc:
        PruebaFacturacionElectronicaAdminService.ejecutar(99)
    assert exc.value.etapa == "validacion_empresa"


def test_tenant_operacion_context_desactiva_force_default_db():
    _thread_locals.force_default_db = True
    assert is_force_default_db_request() is True
    with _tenant_operacion_context("company_15"):
        assert is_force_default_db_request() is False
    assert is_force_default_db_request() is True
    delattr(_thread_locals, "force_default_db")


def test_prefijo_documento_prueba_usa_config_prueba_fe_admin():
    with patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service.settings"
    ) as mock_settings:
        mock_settings.PRUEBA_FE_ADMIN_PREFIJO = "."
        prefijo = PruebaFacturacionElectronicaAdminService._prefijo_bodega_para_documento_prueba(
            object(), "empresa_15"
        )
    assert prefijo == "."


def test_esperar_tras_pago_no_reenvia_si_ya_esta_enviando(mocker):
    documento = mocker.Mock(prefijo=".", numero_documento=10)
    de = mocker.Mock(
        estado_envio=EstadoEnvioChoices.ENVIANDO,
        cufe="",
        response_mensaje="",
    )
    with patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service.Documento.objects"
    ) as doc_objects, patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service.DocumentoElectronico.objects"
    ) as de_objects, patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service.ejecutar_envio_facturacion_electronica"
    ) as mock_enviar, patch.object(
        PruebaFacturacionElectronicaAdminService,
        "_esperar_respuesta_dian",
        return_value={"exito": True, "cufe": "X"},
    ):
        doc_objects.using.return_value.get.return_value = documento
        de_objects.using.return_value.filter.return_value.first.return_value = de

        resultado = PruebaFacturacionElectronicaAdminService._esperar_documento_electronico_tras_pago(
            documento_id=1,
            empresa_id=EMPRESA_PRUEBA_ID,
            using_db="company_15",
            user=mocker.Mock(),
            etiqueta="factura",
        )

    mock_enviar.assert_not_called()
    assert resultado["exito"] is True


@pytest.mark.django_db
@override_settings(ADMIN_SERVICE_TOKEN=TOKEN)
def test_internal_post_con_force_default_db_usa_alias_tenant_en_crear_documento(
    mocker,
):
    """E2E hallazgo 1: /api/internal/ no debe dejar crear_documento en default."""
    tenant_alias = "tenant_prueba_fe_alias"
    _thread_locals.force_default_db = True

    mocker.patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service.get_company_db_name",
        return_value=tenant_alias,
    )
    mocker.patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service.cache.add",
        return_value=True,
    )
    mocker.patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service.cache.delete",
    )
    service_user = mocker.Mock(pk=167)
    mocker.patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service."
        "PruebaFacturacionElectronicaAdminService._obtener_usuario_servicio",
        return_value=service_user,
    )
    mocker.patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service."
        "PruebaFacturacionElectronicaAdminService._asegurar_usuario_en_tenant",
        return_value=service_user,
    )

    mocker.patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service."
        "PruebaFacturacionElectronicaAdminService._preparar_usuario_servicio_para_documentos",
        return_value=service_user,
    )

    db_durante_crear = {}

    def fake_crear_factura_con_item(user, using_db):
        db_durante_crear["alias"] = using_db
        raise PruebaFacturacionElectronicaAdminError(
            mensaje="corte test",
            etapa="crear_factura",
        )

    mocker.patch(
        "ewoa.inventory.services.prueba_facturacion_electronica_admin_service."
        "PruebaFacturacionElectronicaAdminService._crear_factura_con_item",
        side_effect=fake_crear_factura_con_item,
    )

    client = APIClient()
    response = client.post(
        f"/api/internal/empresas/{EMPRESA_PRUEBA_ID}/prueba-facturacion-electronica/",
        {},
        format="json",
        HTTP_X_ERP_SERVICE_TOKEN=TOKEN,
    )

    assert response.status_code == 422
    assert response.data.get("etapa") == "crear_factura"
    assert db_durante_crear.get("alias") == tenant_alias
    if hasattr(_thread_locals, "force_default_db"):
        delattr(_thread_locals, "force_default_db")
