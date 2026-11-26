"""Tests almacenamiento y descarga de XML DIAN desde respuesta Factlatam."""

import base64
import json

import pytest
from django.urls import resolve
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.inventory.errors.errores_documento_electronico import (
    DocumentoElectronicoXmlNoDisponibleError,
)
from ewoa.inventory.services.documento_electronico_services import (
    DocumentoElectronicoService,
)
from ewoa.inventory.tests.factories import (
    DocumentoElectronicoFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.views.documentos import DocumentoViewSet
from ewoa.users.tests.factories import AdminFactory

SAMPLE_INVOICE_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    "<Invoice><cbc:ID>FVPO649</cbc:ID></Invoice>"
)
SAMPLE_INVOICE_XML_B64 = base64.b64encode(SAMPLE_INVOICE_XML.encode("utf-8")).decode(
    "ascii"
)


@pytest.mark.unit
class TestExtraerDocumentoXmlFactlatam:
    def test_extrae_invoicexml_base64(self):
        xml = DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
            {"invoicexml": SAMPLE_INVOICE_XML_B64}
        )
        assert xml == SAMPLE_INVOICE_XML

    def test_prioriza_attacheddocument_sobre_invoicexml(self):
        attached_xml = '<?xml version="1.0"?><AttachedDocument/>'
        attached = base64.b64encode(attached_xml.encode("utf-8")).decode("ascii")
        xml = DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
            {
                "invoicexml": SAMPLE_INVOICE_XML_B64,
                "attacheddocument": attached,
            }
        )
        assert xml == attached_xml

    def test_usa_invoicexml_si_no_hay_attacheddocument(self):
        xml = DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
            {"invoicexml": SAMPLE_INVOICE_XML_B64}
        )
        assert xml == SAMPLE_INVOICE_XML

    def test_extrae_xml_de_evento_applicationresponse(self):
        ar_xml = '<?xml version="1.0"?><ApplicationResponse><cbc:ID>1</cbc:ID></ApplicationResponse>'
        ar_b64 = base64.b64encode(ar_xml.encode("utf-8")).decode("ascii")
        xml = DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
            {"applicationresponsexml": ar_b64}
        )
        assert xml == ar_xml

    def test_extrae_xml_anidado_en_response(self):
        xml = DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
            {"response": {"invoicexml": SAMPLE_INVOICE_XML_B64}}
        )
        assert xml == SAMPLE_INVOICE_XML

    def test_retorna_none_si_no_hay_xml(self):
        assert (
            DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam({})
            is None
        )
        assert (
            DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
                {"invoicexml": "no-es-base64-valido"}
            )
            is None
        )

    def test_no_reemplaza_invoice_con_application_response(self):
        assert (
            DocumentoElectronicoService._debe_reemplazar_documento_xml(
                SAMPLE_INVOICE_XML,
                '<?xml version="1.0"?><ApplicationResponse/>',
            )
            is False
        )

    def test_si_reemplaza_si_no_hay_xml_previo(self):
        assert DocumentoElectronicoService._debe_reemplazar_documento_xml(
            None, SAMPLE_INVOICE_XML
        )


@pytest.mark.unit
def test_procesar_respuesta_dian_incluye_documento_xml():
    respuesta = {
        "success": True,
        "cufe": "abc123",
        "invoicexml": SAMPLE_INVOICE_XML_B64,
        "ResponseDian": {},
    }
    resultado = DocumentoElectronicoService.procesar_respuesta_dian(respuesta)
    assert resultado["documento_xml"] == SAMPLE_INVOICE_XML


@pytest.mark.unit
def test_procesar_respuesta_dian_mapea_cude_de_nota_credito_a_cufe():
    cude = "96d51e7e61ff53fe8a4a2377026dcd72faf1fb27f8e586f96daf7a9e2d115575"
    respuesta = {
        "success": True,
        "cude": cude,
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendBillSyncResponse": {
                        "SendBillSyncResult": {
                            "IsValid": "true",
                            "StatusCode": "00",
                            "XmlDocumentKey": cude,
                        }
                    }
                }
            }
        },
    }
    resultado = DocumentoElectronicoService.procesar_respuesta_dian(respuesta)
    assert resultado["cufe"] == cude


@pytest.mark.unit
def test_route_descargar_xml_electronico_exists():
    match = resolve("/api/inventario/documentos-inv/1/descargar-xml-electronico/")
    assert match.url_name == "documentos-inv-descargar-xml-electronico"


@pytest.mark.django_db
@pytest.mark.unit
class TestDescargarXmlDocumento:
    def _user_with_view(self):
        return AdminFactory()

    def test_descarga_xml_almacenado(self):
        user = self._user_with_view()
        tipo = TipoDocumentoFactory(es_documento_electronico=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo="FVPO",
            numero_documento=649,
        )
        DocumentoElectronicoFactory(
            documento=documento,
            documento_xml=SAMPLE_INVOICE_XML,
            response_object=json.dumps({"urlinvoicexml": "FES-FVPO649.xml"}),
        )

        buffer, filename, content_type = (
            DocumentoElectronicoService.descargar_xml_documento(user, documento.id)
        )
        assert content_type == "application/xml"
        assert filename == "FES-FVPO649.xml"
        assert buffer.read().decode("utf-8") == SAMPLE_INVOICE_XML

    def test_error_si_no_hay_xml(self):
        user = self._user_with_view()
        tipo = TipoDocumentoFactory(es_documento_electronico=True)
        documento = DocumentoFactory(tipo_de_documento=tipo)
        DocumentoElectronicoFactory(documento=documento, documento_xml=None)

        with pytest.raises(DocumentoElectronicoXmlNoDisponibleError):
            DocumentoElectronicoService.descargar_xml_documento(user, documento.id)


@pytest.mark.django_db
@pytest.mark.unit
class TestDescargarXmlElectronicoView:
    def test_get_descarga_xml(self, monkeypatch):
        user = AdminFactory()
        monkeypatch.setattr(
            DocumentoViewSet,
            "get_permissions",
            lambda self: [],
        )
        tipo = TipoDocumentoFactory(es_documento_electronico=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo="FVPO",
            numero_documento=649,
        )
        DocumentoElectronicoFactory(
            documento=documento,
            documento_xml=SAMPLE_INVOICE_XML,
        )

        factory = APIRequestFactory()
        request = factory.get(
            f"/api/inventario/documentos-inv/{documento.id}/descargar-xml-electronico/"
        )
        force_authenticate(request, user=user)
        view = DocumentoViewSet.as_view({"get": "descargar_xml_electronico"})
        response = view(request, pk=documento.id)

        assert response.status_code == 200
        assert response["Content-Type"] == "application/xml"
        assert (
            b"".join(response.streaming_content).decode("utf-8") == SAMPLE_INVOICE_XML
        )

    def test_get_404_sin_xml(self, monkeypatch):
        user = AdminFactory()
        monkeypatch.setattr(
            DocumentoViewSet,
            "get_permissions",
            lambda self: [],
        )
        tipo = TipoDocumentoFactory(es_documento_electronico=True)
        documento = DocumentoFactory(tipo_de_documento=tipo)
        DocumentoElectronicoFactory(documento=documento, documento_xml=None)

        factory = APIRequestFactory()
        request = factory.get(
            f"/api/inventario/documentos-inv/{documento.id}/descargar-xml-electronico/"
        )
        force_authenticate(request, user=user)
        view = DocumentoViewSet.as_view({"get": "descargar_xml_electronico"})
        response = view(request, pk=documento.id)

        assert response.status_code == 404
