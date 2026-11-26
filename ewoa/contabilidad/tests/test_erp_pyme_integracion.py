"""
Tests integración ERP Pyme (HU #1).
"""

import os
import time
from unittest.mock import patch

import pytest
from rest_framework import status

from ewoa.contabilidad.constants.erp_pyme_integracion import (
    EN_PROCESO,
    ENVIADO_OK,
    ERP_PYME_ORIGEN_UNNO,
    ERP_PYME_URL_API_DEFAULT,
    ERROR_ENVIO,
    ORIGEN_INVENTORY,
)
from ewoa.contabilidad.models.erp_pyme_envio import ErpPymeEnvio
from ewoa.contabilidad.models.erp_pyme_integracion_config import (
    ErpPymeIntegracionConfig,
)
from ewoa.contabilidad.services.erp_pyme_envio_service import ErpPymeEnvioService
from ewoa.contabilidad.services.erp_pyme_payload_builder import ErpPymePayloadBuilder
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.models.tasa_impuestos import DianMotivosNotasDC, TipoNotaChoices
from ewoa.inventory.tests.factories import (
    DocumentoElectronicoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db


def _empresa_tenant_para_webhook():
    """
    Empresa con bd_schema apuntando a la BD de pytest (mismo Postgres que default).
    """
    from cryptography.fernet import Fernet
    from django.conf import settings

    from ewoa.core.tests.factories import SuscriptorEmpresaFactory

    default_db = settings.DATABASES["default"]
    test_db_name = default_db["NAME"]
    test_user = default_db.get("USER") or "postgres"
    test_password = default_db.get("PASSWORD") or ""
    test_host = default_db.get("HOST") or "localhost"
    test_port = str(default_db.get("PORT") or "5432")

    fernet = Fernet(settings.FERNET_KEY)
    encrypted_pw = fernet.encrypt(test_password.encode()).decode()

    empresa = SuscriptorEmpresaFactory()
    empresa.bd_schema = test_db_name
    empresa.bd_host = test_host
    empresa.bd_port = test_port
    empresa.save(update_fields=["bd_schema", "bd_host", "bd_port"])

    suscriptor = empresa.suscriptor
    suscriptor.bd_schema = test_db_name
    suscriptor.bd_user_name = test_user
    suscriptor.bd_password_user = encrypted_pw
    suscriptor.bd_host = test_host
    suscriptor.bd_port = test_port
    suscriptor.save(
        update_fields=[
            "bd_schema",
            "bd_user_name",
            "bd_password_user",
            "bd_host",
            "bd_port",
        ]
    )
    return empresa


def _sync_webhook_index(config: ErpPymeIntegracionConfig, empresa) -> None:
    from ewoa.contabilidad.models.erp_pyme_webhook_index import ErpPymeWebhookIndex

    ErpPymeWebhookIndex.objects.using("default").update_or_create(
        empresa_id=empresa.id,
        defaults={"webhook_token": config.webhook_token},
    )


@pytest.fixture
def config_erp_pyme():
    empresa = _empresa_tenant_para_webhook()
    config = ErpPymeIntegracionConfig.objects.create(
        activo=True,
        url_api="https://erp-pyme.test/api/",
        webhook_url="https://api.test/contabilidad/erp-pyme/webhook/",
        codigo_documento_oceanic="FV",
        patron_contable_oceanic="01",
    )
    config.establecer_token("token-secreto")
    config.save()
    _sync_webhook_index(config, empresa)
    return config


@pytest.fixture
def tipo_factura_venta():
    return TipoDocumentoFactory(
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )


class TestErpPymeIntegracionConfig:
    def test_obtener_config_vacia(self, api_client):
        admin = AdminFactory()
        api_client.force_authenticate(user=admin)
        response = api_client.get("/api/contabilidad/configuracion/erp-pyme/")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["activo"] is False

    def test_guardar_config(self, api_client):
        admin = AdminFactory()
        tipo = TipoDocumentoFactory(activo=True)
        api_client.force_authenticate(user=admin)
        response = api_client.patch(
            "/api/contabilidad/configuracion/erp-pyme/",
            {
                "activo": True,
                "url_api": "https://erp-pyme.test/api/",
                "token": "mi-token",
                "recibos_caja_habilitado": True,
                "codigo_documento_oceanic": "FV",
                "patron_contable_oceanic": "01",
                "tipos_documento_ids": [tipo.id],
            },
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["activo"] is True
        assert response.data["data"]["tiene_token"] is True
        assert response.data["data"]["codigo_documento_oceanic"] == "FV"
        assert response.data["data"]["patron_contable_oceanic"] == "01"
        assert len(response.data["data"]["tipos_documento_habilitados"]) == 1
        assert response.data["data"]["tiene_ipc_token"] is True
        assert "ipc_token_generado" in response.data["data"]

    def test_generar_ipc_token(self, api_client):
        admin = AdminFactory()
        api_client.force_authenticate(user=admin)
        response = api_client.post(
            "/api/contabilidad/configuracion/erp-pyme/generar-token-ipc/",
            {},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["tiene_ipc_token"] is True
        assert response.data["data"]["ipc_token_generado"]

    def test_webhook_rechaza_sin_bearer(self, api_client, config_erp_pyme):
        config_erp_pyme.establecer_ipc_token("ipc-secreto-test")
        config_erp_pyme.save()
        url = f"/api/contabilidad/erp-pyme/webhook/{config_erp_pyme.webhook_token}/"
        response = api_client.post(url, {"uuid": "x", "resultado": "ok"}, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_webhook_rechaza_bearer_invalido(self, api_client, config_erp_pyme):
        config_erp_pyme.establecer_ipc_token("ipc-secreto-test")
        config_erp_pyme.save()
        url = f"/api/contabilidad/erp-pyme/webhook/{config_erp_pyme.webhook_token}/"
        response = api_client.post(
            url,
            {"uuid": "x", "resultado": "ok"},
            format="json",
            HTTP_AUTHORIZATION="Bearer token-incorrecto",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_webhook_acepta_bearer_valido(self, api_client, config_erp_pyme):
        config_erp_pyme.establecer_ipc_token("ipc-secreto-test")
        config_erp_pyme.save()
        url = f"/api/contabilidad/erp-pyme/webhook/{config_erp_pyme.webhook_token}/"
        response = api_client.post(
            url,
            {"uuid": "inexistente", "resultado": "ok"},
            format="json",
            HTTP_AUTHORIZATION="Bearer ipc-secreto-test",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST


class TestErpPymePayloadBuilder:
    def test_nit_empresa_usa_empresa_del_tenant(self):
        from ewoa.core.middleware import _thread_locals

        SuscriptorEmpresaFactory(nit="123789")
        empresa_actual = SuscriptorEmpresaFactory(nit="9013808841")
        _thread_locals.current_empresa = empresa_actual
        try:
            assert ErpPymePayloadBuilder.nit_empresa() == "9013808841"
        finally:
            _thread_locals.current_empresa = None

    def test_fv_payload_origen_unno(self, config_erp_pyme, tipo_factura_venta):
        documento = DocumentoFactory(tipo_de_documento=tipo_factura_venta)
        DocumentoItemFactory(documento=documento)
        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )
        assert built["origen"] == ERP_PYME_ORIGEN_UNNO
        assert built["info_json"]["sistema_origen"] == "UNNO"
        assert built["info_json"]["documento_unno_id"] == documento.id

    def test_tercero_sistext_persona_juridica_nit(self):
        from ewoa.common.models.tercero import TerceroEmail, TerceroTelefono
        from ewoa.common.tests.factories import (
            CiudadFactory,
            TerceroFactory,
            TipoDeIdentificacionFactory,
        )

        tipo_nit = TipoDeIdentificacionFactory(
            codigo_dian="31",
            requiere_nombre_completo=False,
        )
        ciudad = CiudadFactory(codigo_dane="66001")
        tercero = TerceroFactory(
            tipo_identificacion=tipo_nit,
            identificacion="10100200",
            descripcion="GOBERNACION DE RISARALDA",
            direccion="CLL 19 13 17",
            ciudad=ciudad,
        )
        TerceroEmail.objects.create(tercero=tercero, email="no-tiene@gmail.com")
        TerceroTelefono.objects.create(tercero=tercero, telefono="3002004050")

        built = ErpPymePayloadBuilder._serializar_tercero(tercero)

        assert built["nit"] == 10100200
        assert built["razon_social"] == "GOBERNACION DE RISARALDA"
        assert "nombre1" not in built
        assert built["tipo_documento_dian"] == "31"
        assert built["responsabilidades_dian"] == [{"codigo_dian": "R-99-PN"}]
        assert built["tipos_de_impuesto_dian"] == [{"codigo_dian": "ZZ"}]

    def test_tercero_sistext_persona_cedula(self):
        from ewoa.common.models.tercero import TerceroEmail
        from ewoa.common.tests.factories import (
            CiudadFactory,
            TerceroFactory,
            TipoDeIdentificacionFactory,
        )

        tipo_cc = TipoDeIdentificacionFactory(
            codigo_dian="13",
            requiere_nombre_completo=True,
        )
        ciudad = CiudadFactory(codigo_dane="66001")
        tercero = TerceroFactory(
            tipo_identificacion=tipo_cc,
            identificacion="10100200",
            nombre_1="PRUEBA",
            nombre_2="PRUEBA",
            apellido_1="PRUEBA",
            apellido_2="PRUEBA",
            direccion="cl 1 2 3",
            ciudad=ciudad,
        )
        TerceroEmail.objects.create(tercero=tercero, email="no-tiene@gmail.com")

        built = ErpPymePayloadBuilder._serializar_tercero(tercero)

        assert built["nit"] == 10100200
        assert built["nombre1"] == "PRUEBA"
        assert built["apellido2"] == "PRUEBA"
        assert "razon_social" not in built
        assert built["tipo_documento_dian"] == "13"

    def test_fv_payload_incluye_cufe_si_enviado_dian(
        self, config_erp_pyme, tipo_factura_venta
    ):
        from ewoa.inventory.models.documentos import EstadoEnvioChoices

        documento = DocumentoFactory(tipo_de_documento=tipo_factura_venta)
        DocumentoItemFactory(documento=documento)
        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-TEST-123456",
        )
        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )
        assert built["cufe"] == "CUFE-TEST-123456"
        assert built["info_json"]["cufe"] == "CUFE-TEST-123456"

    def test_fv_payload_sin_cufe_si_no_enviado_dian(
        self, config_erp_pyme, tipo_factura_venta
    ):
        from ewoa.inventory.models.documentos import EstadoEnvioChoices

        documento = DocumentoFactory(tipo_de_documento=tipo_factura_venta)
        DocumentoItemFactory(documento=documento)
        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            cufe="CUFE-TEST-123456",
        )
        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )
        assert "cufe" not in built
        assert "cufe" not in built["info_json"]

    def test_fv_payload_cufe_lee_bd_aunque_relacion_cacheada(
        self, config_erp_pyme, tipo_factura_venta
    ):
        from ewoa.inventory.models.documentos import Documento, EstadoEnvioChoices

        documento = DocumentoFactory(tipo_de_documento=tipo_factura_venta)
        DocumentoItemFactory(documento=documento)
        doc_elec = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            cufe="",
        )
        documento = Documento.objects.prefetch_related("documentos_electronicos").get(
            pk=documento.pk
        )
        doc_elec.estado_envio = EstadoEnvioChoices.ENVIADO
        doc_elec.cufe = "CUFE-FRESCO-BD"
        doc_elec.save(update_fields=["estado_envio", "cufe", "updated_at"])
        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )
        assert built["cufe"] == "CUFE-FRESCO-BD"

    def test_inyectar_cufe_en_payload_si_falta_tras_poll(
        self, config_erp_pyme, tipo_factura_venta
    ):
        from ewoa.inventory.models.documentos import EstadoEnvioChoices

        documento = DocumentoFactory(tipo_de_documento=tipo_factura_venta)
        DocumentoItemFactory(documento=documento)
        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="CUFE-DESPUES-POLL",
        )
        payload = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )
        payload.pop("cufe", None)
        payload["info_json"].pop("cufe", None)

        inyectado = ErpPymePayloadBuilder.inyectar_cufe_en_payload_desde_bd(
            payload, documento.id
        )
        assert inyectado["cufe"] == "CUFE-DESPUES-POLL"
        assert inyectado["info_json"]["cufe"] == "CUFE-DESPUES-POLL"

    def test_items_usan_codigo_externo_producto_y_bodega(
        self, config_erp_pyme, tipo_factura_venta
    ):
        from ewoa.inventory.tests.factories import BodegaFactory, ProductoFactory

        producto = ProductoFactory(codigo="prd-unno-01", codigo_externo="OTRO")
        bodega = BodegaFactory(codigo_externo="BD-01", prefijo="B1")
        documento = DocumentoFactory(tipo_de_documento=tipo_factura_venta)
        DocumentoItemFactory(documento=documento, producto=producto, bodega=bodega)
        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )
        item = built["documento_items"][0]
        assert item["codigo_externo"] == "prd-unno-01"
        assert item["bodega_externa"] == "BD-01"

    def test_nota_credito_fv_payload(self, config_erp_pyme):
        tipo_fv = TipoDocumentoFactory(
            activo=True,
            codigo="FEP",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            activo=True,
            codigo="NPC",
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        config_erp_pyme.codigo_documento_oceanic = ""
        config_erp_pyme.save(update_fields=["codigo_documento_oceanic"])

        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            prefijo=".",
            numero_documento=100200,
        )
        DocumentoItemFactory(documento=fv)
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
            prefijo=".",
            numero_documento=100201,
        )
        DocumentoItemFactory(documento=nc)
        motivo = DianMotivosNotasDC.objects.create(
            tipo_nota=TipoNotaChoices.CREDITO,
            codigo="2",
            descripcion="Anulación",
        )
        DocumentoElectronicoFactory(documento=nc, motivo_nota_dian=motivo)

        built = ErpPymePayloadBuilder.nota_credito_fv_sistext(
            nc, config=config_erp_pyme
        )

        assert built["tipo_documento"] == "nc_fv"
        assert "codigo_documento" not in built
        assert "patron_contable" not in built
        assert built["nota_credito_info"] == {
            "factura_origen_prefijo": ".",
            "factura_origen_numero": 100200,
            "motivo_dian_codigo": "2",
        }

    def test_factura_compra_payload(self, config_erp_pyme):
        tipo_fc = TipoDocumentoFactory(
            activo=True,
            codigo="FC",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        config_erp_pyme.codigo_documento_oceanic = ""
        config_erp_pyme.save(update_fields=["codigo_documento_oceanic"])

        documento = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            documento_externo="FEL-99001",
        )
        DocumentoItemFactory(documento=documento)
        forma = documento.forma_de_pago
        forma.codigo_externo = "1"
        forma.save(update_fields=["codigo_externo"])

        built = ErpPymePayloadBuilder.factura_compra_sistext(
            documento, config=config_erp_pyme
        )

        assert built["tipo_documento"] == "fc"
        assert "codigo_documento" not in built
        assert "patron_contable" not in built
        assert built["doc_proveedor"] == "FEL-99001"
        assert built["forma_de_pago"] == 1
        assert "vendedor_codigo" not in built

    def test_factura_compra_payload_usa_costo_unitario(self, config_erp_pyme):
        tipo_fc = TipoDocumentoFactory(
            activo=True,
            codigo="FCP",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            documento_externo="FEL-COMPRA-1",
        )
        item = DocumentoItemFactory(documento=documento, precio_unitario=0)
        item.costo_unitario = 22000
        item.save(update_fields=["costo_unitario"])
        forma = documento.forma_de_pago
        forma.codigo_externo = "1"
        forma.save(update_fields=["codigo_externo"])

        built = ErpPymePayloadBuilder.factura_compra_sistext(
            documento, config=config_erp_pyme
        )

        assert built["documento_items"][0]["precio_unitario"] == 22000.0

    def test_payload_incluye_forma_de_pago_cabecera_con_pagos_detalle(
        self, config_erp_pyme, tipo_factura_venta
    ):
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            forma_de_pago=forma,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(
            documento=documento,
            cantidad=1,
            precio_unitario=1000,
            descuento_porcentaje=0,
            impuesto_iva_porcentaje=19,
        )
        DocumentoPagoFactory(documento=documento, forma_pago=forma, valor_pago=1300)

        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )

        assert built["forma_de_pago"] == 1
        assert built["pagos"] == [{"forma_pago_externo": "1", "valor": 1000.0}]
        assert built["info_json"]["pagos"] == built["pagos"]

    def test_fv_pagos_desde_cabecera_sin_documento_pago(
        self, config_erp_pyme, tipo_factura_venta
    ):
        forma = FormaDePagoFactory(codigo_externo="0", activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            forma_de_pago=forma,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(
            documento=documento,
            cantidad=1,
            precio_unitario=100000,
            descuento_porcentaje=0,
            impuesto_iva_porcentaje=0,
        )

        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )

        assert built["forma_de_pago"] == 0
        assert built["pagos"] == [{"forma_pago_externo": "0", "valor": 100000.0}]

    def test_fv_pagos_incluye_valor_flete(self, config_erp_pyme, tipo_factura_venta):
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            forma_de_pago=forma,
            valor_flete=5000,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(
            documento=documento,
            cantidad=1,
            precio_unitario=1000,
            descuento_porcentaje=0,
            impuesto_iva_porcentaje=19,
        )
        DocumentoPagoFactory(documento=documento, forma_pago=forma, valor_pago=99999)

        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )

        assert built["valor_flete"] == 5000.0
        assert built["pagos"] == [{"forma_pago_externo": "1", "valor": 1000.0}]

    def test_fv_pagos_caso_pasarela_flete_sin_iva_en_pagos(
        self, config_erp_pyme, tipo_factura_venta
    ):
        """
        Oceanic valida pagos contra subtotal ítems (1000), no IVA ni flete.
        """
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            forma_de_pago=forma,
            valor_flete=300,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(
            documento=documento,
            cantidad=1,
            precio_unitario=1000,
            descuento_porcentaje=0,
            impuesto_iva_porcentaje=19,
        )
        DocumentoPagoFactory(documento=documento, forma_pago=forma, valor_pago=1490)

        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )

        assert built["valor_flete"] == 300.0
        assert built["pagos"] == [{"forma_pago_externo": "1", "valor": 1000.0}]

    def test_fv_pagos_consolida_domicilio_y_bolsas_en_valor_flete(
        self, config_erp_pyme, tipo_factura_venta
    ):
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            forma_de_pago=forma,
            valor_flete=1000,
            domicilio_monto=2000,
            valor_total_bolsas=500,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(
            documento=documento,
            cantidad=1,
            precio_unitario=1000,
            descuento_porcentaje=0,
            impuesto_iva_porcentaje=19,
        )
        DocumentoPagoFactory(documento=documento, forma_pago=forma, valor_pago=99999)

        built = ErpPymePayloadBuilder.factura_venta_sistext(
            documento, config=config_erp_pyme
        )

        assert built["valor_flete"] == 3500.0
        assert built["pagos"] == [{"forma_pago_externo": "1", "valor": 1000.0}]

    def test_fc_incluye_pagos_y_forma_de_pago_entera(self, config_erp_pyme):
        tipo_fc = TipoDocumentoFactory(
            activo=True,
            codigo="FCP",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            forma_de_pago=forma,
            documento_externo="789PG",
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(
            documento=documento,
            cantidad=1,
            precio_unitario=0,
            costo_unitario=22000,
            descuento_porcentaje=0,
            impuesto_iva_porcentaje=19,
        )
        DocumentoPagoFactory(documento=documento, forma_pago=forma, valor_pago=26180)

        built = ErpPymePayloadBuilder.factura_compra_sistext(
            documento, config=config_erp_pyme
        )

        assert built["forma_de_pago"] == 1
        assert built["pagos"] == [{"forma_pago_externo": "1", "valor": 22000.0}]
        assert "codigo_documento" not in built
        assert "patron_contable" not in built

    def test_nota_credito_fc_payload_desde_origen(self, config_erp_pyme):
        tipo_fc = TipoDocumentoFactory(
            activo=True,
            codigo="FC",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        tipo_nc = TipoDocumentoFactory(
            activo=True,
            codigo="NCRP",
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        )
        config_erp_pyme.codigo_documento_oceanic = ""
        config_erp_pyme.save(update_fields=["codigo_documento_oceanic"])

        fc = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            documento_externo="FEL-88001",
        )
        DocumentoItemFactory(documento=fc)
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fc,
            documento_externo="",
        )
        DocumentoItemFactory(documento=nc)
        forma = nc.forma_de_pago
        forma.codigo_externo = "1"
        forma.save(update_fields=["codigo_externo"])

        built = ErpPymePayloadBuilder.nota_credito_fc_sistext(
            nc, config=config_erp_pyme
        )

        assert built["tipo_documento"] == "nc_fc"
        assert "codigo_documento" not in built
        assert "patron_contable" not in built
        assert "vendedor_codigo" not in built
        assert "pagos" not in built
        assert built["forma_de_pago"] == 1
        assert built["fact_proveedor"] == "FEL-88001"

    def test_nota_credito_fc_ignora_vendedor_del_documento(self, config_erp_pyme):
        from ewoa.common.tests.factories import VendedoresFactory

        tipo_fc = TipoDocumentoFactory(
            activo=True,
            codigo="FCP",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        tipo_nc = TipoDocumentoFactory(
            activo=True,
            codigo="NCP",
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        )
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        vendedor = VendedoresFactory(codigo_externo="01", activo=True)
        fc = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            documento_externo="FC-ORIGEN-1",
            forma_de_pago=forma,
        )
        DocumentoItemFactory(documento=fc)
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fc,
            forma_de_pago=forma,
            vendedor=vendedor,
            documento_externo="NC-PROV-1",
        )
        DocumentoItemFactory(documento=nc)
        DocumentoPagoFactory(documento=nc, forma_pago=forma, valor_pago=22000)

        built = ErpPymePayloadBuilder.nota_credito_fc_sistext(
            nc, config=config_erp_pyme
        )

        assert built["tipo_documento"] == "nc_fc"
        assert built["fact_proveedor"] == "FC-ORIGEN-1"
        assert built["doc_proveedor"] == "NC-PROV-1"
        assert "vendedor_codigo" not in built
        assert "codigo_documento" not in built
        assert "patron_contable" not in built
        assert "pagos" not in built

    def test_nota_credito_fc_rechaza_clase_incorrecta(self, config_erp_pyme):
        tipo_fv = TipoDocumentoFactory(
            activo=True,
            codigo="FV",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        documento = DocumentoFactory(tipo_de_documento=tipo_fv, documento_externo="X")

        with pytest.raises(ValueError, match="nota crédito de factura de compra"):
            ErpPymePayloadBuilder.nota_credito_fc_sistext(
                documento, config=config_erp_pyme
            )

    def test_dispatcher_por_clase_documento(self, config_erp_pyme):
        tipo_fc = TipoDocumentoFactory(
            activo=True,
            codigo="FC",
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            documento_externo="EXT-1",
        )
        DocumentoItemFactory(documento=documento)

        built = ErpPymePayloadBuilder.documento_inventario_sistext(
            documento, config=config_erp_pyme
        )
        assert built["tipo_documento"] == "fc"


class TestErpPymeEnvioService:
    @patch(
        "ewoa.contabilidad.services.erp_pyme_envio_service.ErpPymeApiClient.enviar_documentos"
    )
    @patch(
        "ewoa.contabilidad.services.erp_pyme_payload_builder.ErpPymePayloadBuilder.nit_empresa",
        return_value="900123456",
    )
    def test_enviar_documento_registra_historial(
        self, mock_nit, mock_enviar, config_erp_pyme, tipo_factura_venta
    ):
        admin = AdminFactory()
        SuscriptorEmpresaFactory(nit="900123456")
        config_erp_pyme.tipos_documento_habilitados.create(
            tipo_documento=tipo_factura_venta
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(documento=documento)
        mock_enviar.return_value = {"uuid": ["abc123def456"], "mensaje": "Registrado"}

        result = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(
            admin, documento
        )

        assert result["aplica"] is True
        assert result["enviado"] is True
        envio = ErpPymeEnvio.objects.get(pk=result["envio_id"])
        assert envio.estado == EN_PROCESO
        assert envio.uuid_pasarela == "abc123def456"
        mock_enviar.assert_called_once()
        payload = mock_enviar.call_args[0][0][0]
        assert payload["tipo_documento"] == "fv"
        assert payload["codigo_documento"] == "FV"
        assert payload["patron_contable"] == "01"
        assert payload["documento_items"][0]["codigo_externo"]
        assert envio.payload_envio["tipo_documento"] == "fv"

    def test_tipo_no_habilitado_no_envia(self, config_erp_pyme):
        admin = AdminFactory()
        tipo = TipoDocumentoFactory()
        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        result = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(
            admin, documento
        )
        assert result["aplica"] is False
        assert result["motivo"] == "tipo_no_habilitado"

    @patch(
        "ewoa.contabilidad.services.erp_pyme_payload_builder.ErpPymePayloadBuilder.nit_empresa",
        return_value="900123456",
    )
    def test_webhook_ipc_marca_enviado_ok(self, mock_nit):
        envio = ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=1,
            prefijo="FV",
            numero_documento="100",
            uuid_pasarela="uuid-webhook-1",
            estado=EN_PROCESO,
        )
        result = ErpPymeEnvioService.procesar_notificacion_webhook(
            {
                "uuid": "uuid-webhook-1",
                "resultado": "ok",
                "nit": "900123456",
                "numero_documento": "FEP-100",
                "documento_id": 999,
            }
        )
        assert result["procesado"] is True
        envio.refresh_from_db()
        assert envio.estado == ENVIADO_OK
        assert envio.numero_documento_oceanic == "FEP-100"
        assert envio.documento_id_oceanic == 999

    @patch(
        "ewoa.contabilidad.services.erp_pyme_payload_builder.ErpPymePayloadBuilder.nit_empresa",
        return_value="900123456",
    )
    def test_webhook_ipc_marca_error(self, mock_nit):
        envio = ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=1,
            prefijo="FV",
            numero_documento="100",
            uuid_pasarela="uuid-webhook-err",
            estado=EN_PROCESO,
        )
        result = ErpPymeEnvioService.procesar_notificacion_webhook(
            {
                "uuid": "uuid-webhook-err",
                "resultado": "error",
                "error": "Producto no asociado",
                "nit": "900123456",
            }
        )
        assert result["procesado"] is True
        envio.refresh_from_db()
        assert envio.estado == ERROR_ENVIO
        assert "Producto" in envio.mensaje

    def test_webhook_ipc_no_revierte_enviado_ok(self):
        envio = ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=1,
            prefijo="FV",
            numero_documento="100",
            uuid_pasarela="uuid-webhook-ok",
            estado=ENVIADO_OK,
        )
        result = ErpPymeEnvioService.procesar_notificacion_webhook(
            {"uuid": "uuid-webhook-ok", "resultado": "error", "error": "Tarde"}
        )
        assert result["procesado"] is False
        assert result["motivo"] == "no_revertir_ok"
        envio.refresh_from_db()
        assert envio.estado == ENVIADO_OK

    @patch(
        "ewoa.contabilidad.services.erp_pyme_envio_service.ErpPymeApiClient.consultar_documento"
    )
    @patch(
        "ewoa.contabilidad.services.erp_pyme_payload_builder.ErpPymePayloadBuilder.nit_empresa",
        return_value="900123456",
    )
    def test_consultar_estado_marca_ok(self, mock_nit, mock_consultar, config_erp_pyme):
        admin = AdminFactory()
        envio = ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=1,
            prefijo="FV",
            numero_documento="100",
            uuid_pasarela="abc123",
            estado=EN_PROCESO,
        )
        mock_consultar.return_value = {
            "codigo": "0",
            "mensaje": "Documento registrado",
            "id": 999,
        }

        result = ErpPymeEnvioService.consultar_estado_envio(admin, envio.id)

        assert result["consultado"] is True
        envio.refresh_from_db()
        assert envio.estado == ENVIADO_OK

    @patch(
        "ewoa.contabilidad.services.erp_pyme_envio_service.ErpPymeApiClient.enviar_documentos"
    )
    @patch(
        "ewoa.contabilidad.services.erp_pyme_payload_builder.ErpPymePayloadBuilder.nit_empresa",
        return_value="900123456",
    )
    def test_no_duplica_envio_si_en_proceso(
        self, mock_nit, mock_enviar, config_erp_pyme, tipo_factura_venta
    ):
        admin = AdminFactory()
        config_erp_pyme.tipos_documento_habilitados.create(
            tipo_documento=tipo_factura_venta
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(documento=documento)
        ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=documento.id,
            prefijo=documento.prefijo,
            numero_documento=str(documento.numero_documento),
            estado=EN_PROCESO,
            uuid_pasarela="uuid-existente",
        )

        result = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(
            admin, documento
        )

        assert result["motivo"] == "ya_enviado"
        mock_enviar.assert_not_called()
        assert ErpPymeEnvio.objects.filter(documento_id=documento.id).count() == 1

    @patch(
        "ewoa.contabilidad.services.erp_pyme_envio_service.ErpPymeApiClient.enviar_documentos"
    )
    @patch(
        "ewoa.contabilidad.services.erp_pyme_payload_builder.ErpPymePayloadBuilder.nit_empresa",
        return_value="900123456",
    )
    def test_reintentar_solo_desde_error_reutiliza_fila(
        self, mock_nit, mock_enviar, config_erp_pyme, tipo_factura_venta
    ):
        admin = AdminFactory()
        config_erp_pyme.tipos_documento_habilitados.create(
            tipo_documento=tipo_factura_venta
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        DocumentoItemFactory(documento=documento)
        envio = ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=documento.id,
            prefijo=documento.prefijo,
            numero_documento=str(documento.numero_documento),
            estado=EN_PROCESO,
        )

        result = ErpPymeEnvioService.reintentar_envio(admin, envio.id)
        assert result["reintentado"] is False
        assert result["motivo"] == "estado_no_reintentable"
        mock_enviar.assert_not_called()

        envio.estado = ERROR_ENVIO
        envio.save(update_fields=["estado"])
        mock_enviar.return_value = {"uuid": ["nuevo-uuid"], "mensaje": "Registrado"}

        result = ErpPymeEnvioService.reintentar_envio(admin, envio.id)
        assert result["reintentado"] is True
        envio.refresh_from_db()
        assert envio.estado == EN_PROCESO
        assert envio.uuid_pasarela == "nuevo-uuid"
        assert ErpPymeEnvio.objects.filter(documento_id=documento.id).count() == 1

    def test_bloqueo_edicion_tras_envio_ok(self):
        documento = DocumentoFactory(estado_edicion=EstadoEdicionChoices.EN_EDICION)
        ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=documento.id,
            prefijo=documento.prefijo,
            numero_documento=str(documento.numero_documento),
            estado=ENVIADO_OK,
        )
        from ewoa.inventory.errors.errores_documento import DocumentoEnviadoErpPymeError
        from ewoa.inventory.services.documento_services import DocumentoService

        with pytest.raises(DocumentoEnviadoErpPymeError):
            DocumentoService._validar_documento_no_enviado_erp_pyme(documento, "editar")


class TestErpPymeFirmaSistext:
    def test_firma_usa_mismos_bytes_que_body_compacto(self):
        from ewoa.contabilidad.services.erp_pyme_firma_util import (
            generar_firma_oc,
            preparar_post_sistext,
            serializar_documentos_sistext,
        )

        docs = [{"tipo_documento": "fv", "numero": 99, "prefijo": "."}]
        body, headers = preparar_post_sistext("901234567", docs, " clave-test ")
        assert body == serializar_documentos_sistext(docs)
        assert headers["X-OC-Firma"] == generar_firma_oc(body, "clave-test")
        assert headers["X-OC-Empresa"] == "901234567"
        assert b" " not in body

    def test_serializa_enteros_y_orden_fv_como_pasarela(self):
        from ewoa.contabilidad.services.erp_pyme_firma_util import (
            serializar_documentos_sistext,
        )

        doc = {
            "tipo_documento": "fv",
            "fecha": "2026-07-07",
            "numero": 156,
            "documento_items": [
                {
                    "codigo_externo": "7",
                    "cantidad": 1.0,
                    "precio_unitario": 100.0,
                }
            ],
        }
        raw = serializar_documentos_sistext([doc]).decode()
        assert raw.startswith('[{"fecha":')
        assert '"cantidad":1,' in raw or '"cantidad":1}' in raw
        assert "1.0" not in raw


class TestErpPymeApiClient:
    def test_normaliza_apipruebas_http_a_https(self):
        from ewoa.contabilidad.services.erp_pyme_api_client import (
            ErpPymeApiClient,
            normalizar_url_api_erp_pyme,
        )

        assert normalizar_url_api_erp_pyme(
            "http://apipruebas.oceanicsa.com/api/"
        ).startswith("https://apipruebas.oceanicsa.com/")
        cliente = ErpPymeApiClient(
            url_api="http://apipruebas.oceanicsa.com/",
            token="t",
            nit_empresa="900",
        )
        assert cliente.base_url.startswith("https://")

    def test_ruta_envio_fv_usa_v11(self):
        from unittest.mock import patch

        from ewoa.contabilidad.services.erp_pyme_api_client import ErpPymeApiClient

        cliente = ErpPymeApiClient(url_api="http://test/", token="t", nit_empresa="900")
        with patch.object(
            cliente, "_post_raw", return_value={"uuid": ["abc"]}
        ) as mock_post:
            cliente.enviar_documentos([{"tipo_documento": "fv", "numero": 1}])
        assert "documentos/v1.1/" in mock_post.call_args[0][0]

    def test_ruta_envio_nc_venta_usa_documentos_base(self):
        from unittest.mock import patch

        from ewoa.contabilidad.services.erp_pyme_api_client import ErpPymeApiClient

        cliente = ErpPymeApiClient(url_api="http://test/", token="t", nit_empresa="900")
        with patch.object(
            cliente, "_post_raw", return_value={"raw": "Registrado [UUID: nc-uuid]"}
        ) as mock_post:
            cliente.enviar_documentos([{"tipo_documento": "nc", "numero": 1}])
        url = mock_post.call_args[0][0]
        assert "documentos/" in url
        assert "v1.1" not in url

    def test_ruta_envio_nc_fc_usa_documentos_base(self):
        from unittest.mock import patch

        from ewoa.contabilidad.services.erp_pyme_api_client import ErpPymeApiClient

        cliente = ErpPymeApiClient(url_api="http://test/", token="t", nit_empresa="900")
        with patch.object(
            cliente, "_post_raw", return_value={"raw": "Registrado [UUID: ncfc-uuid]"}
        ) as mock_post:
            cliente.enviar_documentos([{"tipo_documento": "nc_fc", "numero": 1}])
        url = mock_post.call_args[0][0]
        assert "documentos/" in url
        assert "v1.1" not in url

    def test_ruta_envio_fc_usa_documentos_base(self):
        from unittest.mock import patch

        from ewoa.contabilidad.services.erp_pyme_api_client import ErpPymeApiClient

        cliente = ErpPymeApiClient(url_api="http://test/", token="t", nit_empresa="900")
        with patch.object(
            cliente, "_post_raw", return_value={"raw": "Registrado [UUID: fc-uuid]"}
        ) as mock_post:
            cliente.enviar_documentos([{"tipo_documento": "fc", "numero": 1}])
        url = mock_post.call_args[0][0]
        assert "documentos/" in url
        assert "v1.1" not in url

    def test_extraer_uuid_desde_texto_pasarela(self):
        from ewoa.contabilidad.services.erp_pyme_api_client import ErpPymeApiClient

        uuid = ErpPymeApiClient.extraer_uuid(
            {
                "data": "Registrado en Pasarela [UUID: ['52689b5f309142b090a381bafad2e98a']]"
            }
        )
        assert uuid == "52689b5f309142b090a381bafad2e98a"

    def test_post_4xx_con_codigo_lanza_error(self):
        from unittest.mock import MagicMock

        from ewoa.contabilidad.services.erp_pyme_api_client import (
            ErpPymeApiClient,
            ErpPymeApiError,
        )

        response = MagicMock()
        response.status_code = 400
        response.content = b'{"codigo": 9, "mensaje": "NIT invalido"}'
        response.json.return_value = {"codigo": 9, "mensaje": "NIT invalido"}

        with pytest.raises(ErpPymeApiError):
            ErpPymeApiClient._parse_response(response, strict_http_ok=True)

    def test_get_4xx_con_codigo_devuelve_data(self):
        from unittest.mock import MagicMock

        from ewoa.contabilidad.services.erp_pyme_api_client import ErpPymeApiClient

        response = MagicMock()
        response.status_code = 400
        response.content = b'{"codigo": "9", "mensaje": "UUID no encontrado"}'
        response.json.return_value = {"codigo": "9", "mensaje": "UUID no encontrado"}

        data = ErpPymeApiClient._parse_response(response, strict_http_ok=False)
        assert data["codigo"] == "9"


class TestErpPymeHistorialApi:
    def test_listar_historial(self, api_client):
        admin = AdminFactory()
        ErpPymeEnvio.objects.create(
            origen=ORIGEN_INVENTORY,
            documento_id=10,
            prefijo="FV",
            numero_documento="1",
            estado=ERROR_ENVIO,
            mensaje="Timeout",
        )
        api_client.force_authenticate(user=admin)
        response = api_client.get("/api/contabilidad/erp-pyme/envios/")
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data["data"]) == 1
        assert response.data["count"] == 1
        assert response.data["data"][0]["mensaje"] == "Timeout"

    def test_listar_historial_paginado(self, api_client):
        admin = AdminFactory()
        for idx in range(3):
            ErpPymeEnvio.objects.create(
                origen=ORIGEN_INVENTORY,
                documento_id=idx,
                prefijo="FV",
                numero_documento=str(idx),
                estado=ERROR_ENVIO,
                mensaje=f"Err {idx}",
            )
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            "/api/contabilidad/erp-pyme/envios/",
            {"page": 2, "page_size": 1},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 3
        assert len(response.data["data"]) == 1


@pytest.mark.skipif(
    not os.environ.get("ERP_PYME_SECRET"),
    reason="Requiere ERP_PYME_SECRET para API Oceanic real",
)
class TestErpPymeE2eOceanic:
    """
    E2E contra api.oceanicsa.com — primer documento FV + codigo_externo.
    """

    def test_flujo_completo_primer_documento(self):
        from ewoa.common.models.tercero import TerceroEmail
        from ewoa.common.tests.factories import VendedoresFactory
        from ewoa.contabilidad.services.erp_pyme_payload_builder import (
            ErpPymePayloadBuilder,
        )
        from ewoa.inventory.errors.errores_documento import DocumentoEnviadoErpPymeError
        from ewoa.inventory.services.documento_services import DocumentoService
        from ewoa.inventory.tests.factories import (
            FormaDePagoFactory,
            ProductoFactory,
            TerceroFactory,
        )

        nit = os.environ.get("ERP_PYME_NIT", "10121823").strip()
        url = os.environ.get("ERP_PYME_URL", ERP_PYME_URL_API_DEFAULT).strip()
        codigo_doc = os.environ.get("ERP_PYME_CODIGO_DOC", "FEP")
        patron = os.environ.get("ERP_PYME_PATRON", "FEP")
        codigo_producto = os.environ.get("ERP_PYME_CODIGO_EXTERNO", "EWO-TEST-001")

        admin = AdminFactory()
        config = ErpPymeIntegracionConfig.objects.create(
            activo=True,
            url_api=url,
            codigo_documento_oceanic=codigo_doc,
            patron_contable_oceanic=patron,
        )
        config.establecer_token(os.environ["ERP_PYME_SECRET"])
        config.save()

        SuscriptorEmpresaFactory(nit=nit)
        tipo = TipoDocumentoFactory(
            activo=True,
            codigo=codigo_doc,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        config.tipos_documento_habilitados.create(tipo_documento=tipo)

        producto = ProductoFactory(codigo=codigo_producto, activo=True)
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        vendedor = VendedoresFactory(codigo_externo="01", activo=True)
        tercero = TerceroFactory(activo=True, identificacion="54787872")
        TerceroEmail.objects.create(tercero=tercero, email="prueba@oceanic.test")
        numero = int(time.time()) % 900000000 + 100000000

        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=".",
            numero_documento=numero,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            tercero=tercero,
            forma_de_pago=forma,
            vendedor=vendedor,
            anulado=False,
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=1,
            precio_unitario=1000,
            impuesto_iva_porcentaje=19,
        )

        built = ErpPymePayloadBuilder.factura_venta_sistext(documento, config=config)
        assert built["documento_items"][0]["codigo_externo"] == codigo_producto
        assert built["codigo_documento"] == codigo_doc

        envio_result = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(
            admin, documento
        )
        assert envio_result["aplica"] is True
        assert envio_result["enviado"] is True

        envio = ErpPymeEnvio.objects.get(pk=envio_result["envio_id"])
        assert envio.estado == EN_PROCESO
        assert envio.uuid_pasarela

        consulta = ErpPymeEnvioService.consultar_estado_envio(admin, envio.id)
        assert consulta["consultado"] is True

        wh = ErpPymeEnvioService.procesar_notificacion_webhook(
            {
                "uuid": envio.uuid_pasarela,
                "resultado": "ok",
                "nit": nit,
                "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
                "documento_id": 12345,
            }
        )
        assert wh["procesado"] is True
        envio.refresh_from_db()
        assert envio.estado == ENVIADO_OK

        with pytest.raises(DocumentoEnviadoErpPymeError):
            DocumentoService._validar_documento_no_enviado_erp_pyme(documento, "editar")


class TestErpPymeEnvioMasivo:
    def test_resumen_cuenta_candidato_cerrado(
        self, config_erp_pyme, tipo_factura_venta
    ):
        from datetime import date

        from ewoa.contabilidad.services.erp_pyme_envio_masivo_service import (
            ErpPymeEnvioMasivoService,
            FiltrosErpPymeEnvioMasivo,
        )

        admin = AdminFactory()
        config_erp_pyme.tipos_documento_habilitados.create(
            tipo_documento=tipo_factura_venta
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_factura_venta,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            fecha=date.today(),
        )
        DocumentoItemFactory(documento=documento)
        filtros = FiltrosErpPymeEnvioMasivo(
            fecha_desde=date.today(),
            fecha_hasta=date.today(),
            tipo_documento_ids=(tipo_factura_venta.id,),
        )
        data = ErpPymeEnvioMasivoService.resumen(admin, filtros)
        assert data["candidatos"] >= 1
        assert data["integracion_activa"] is True
        assert any(f["documento_id"] == documento.id for f in data["documentos"])
