"""Tests — crear documento desde XML (factura compra usa consecutivo ERP)."""

from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TipoDeIdentificacionFactory
from ewoa.inventory.constants.documento_constants import DianTiposOperacionConstants
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)
from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones
from ewoa.inventory.models.tipo_documento import TipoDocumentoConsecutivo
from ewoa.inventory.services.documento_desde_xml_service import DocumentoDesdeXmlService
from ewoa.inventory.tests.factories import BodegaFactory, TipoDocumentoFactory
from ewoa.inventory.utils.xml_cabecera import (
    obtener_datos_cabecera_xml,
    parsear_xml_a_dict,
)

pytestmark = pytest.mark.django_db

NIT_EMPRESA = "900123456"

XML_MINIMO = f"""<?xml version="1.0" encoding="UTF-8"?>
<AttachedDocument xmlns="urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ParentDocumentID>FEL22775</cbc:ParentDocumentID>
  <cbc:IssueDate>2026-07-09</cbc:IssueDate>
  <cac:SenderParty>
    <cac:PartyTaxScheme>
      <cbc:RegistrationName>PROVEEDOR DEMO SAS</cbc:RegistrationName>
      <cbc:CompanyID>901057473</cbc:CompanyID>
    </cac:PartyTaxScheme>
  </cac:SenderParty>
  <cac:ParentDocumentLineReference>
    <cac:DocumentReference>
      <cbc:UUID>cufe-test-fel-22775</cbc:UUID>
    </cac:DocumentReference>
  </cac:ParentDocumentLineReference>
  <cac:Attachment>
    <cac:ExternalReference>
      <cbc:Description><![CDATA[<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>FEL22775</cbc:ID>
  <cbc:IssueDate>2026-07-09</cbc:IssueDate>
  <cbc:UUID>cufe-test-fel-22775</cbc:UUID>
  <cac:AccountingSupplierParty>
    <cac:Party>
      <cac:PartyTaxScheme>
        <cbc:RegistrationName>PROVEEDOR DEMO SAS</cbc:RegistrationName>
        <cbc:CompanyID>901057473</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>
    <cac:Party>
      <cac:PartyTaxScheme>
        <cbc:RegistrationName>EMPRESA TEST</cbc:RegistrationName>
        <cbc:CompanyID>{NIT_EMPRESA}</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingCustomerParty>
</Invoice>]]></cbc:Description>
    </cac:ExternalReference>
  </cac:Attachment>
</AttachedDocument>
"""


def test_cabecera_extrae_nombre_desde_party_tax_scheme():
    data = parsear_xml_a_dict(XML_MINIMO)
    cab = obtener_datos_cabecera_xml(data)
    assert cab["nit"] == "901057473"
    assert cab["numero_factura"] == "FEL22775"
    assert "PROVEEDOR" in cab["nombre_tercero"]
    assert cab["cufe"] == "cufe-test-fel-22775"
    assert cab["nit_adquiriente"] == NIT_EMPRESA


def test_cabecera_extrae_datos_tercero_desde_invoice_embebido():
    """AttachedDocument con Invoice en CDATA: dirección, email, DV, tipo ID."""
    invoice_inner = f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>FEL22775</cbc:ID>
  <cbc:IssueDate>2026-07-09</cbc:IssueDate>
  <cbc:UUID>cufe-test-fel-22775</cbc:UUID>
  <cac:AccountingSupplierParty>
    <cac:Party>
      <cbc:IndustryClassificationCode>6209</cbc:IndustryClassificationCode>
      <cac:PhysicalLocation>
        <cac:Address>
          <cbc:ID>66001</cbc:ID>
          <cbc:CityName>PEREIRA</cbc:CityName>
          <cac:AddressLine><cbc:Line>CLL 11 15 32 PISO 2 LOS ALPES</cbc:Line></cac:AddressLine>
        </cac:Address>
      </cac:PhysicalLocation>
      <cac:PartyTaxScheme>
        <cbc:RegistrationName>SOFTWARE EMPRESARIAL OCEANIC S.A.S</cbc:RegistrationName>
        <cbc:CompanyID schemeID="4" schemeName="31">901057473</cbc:CompanyID>
      </cac:PartyTaxScheme>
      <cac:Contact>
        <cbc:ElectronicMail>F.electronica@oceanicsa.com</cbc:ElectronicMail>
      </cac:Contact>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>
    <cac:Party>
      <cac:PartyTaxScheme>
        <cbc:CompanyID>{NIT_EMPRESA}</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingCustomerParty>
</Invoice>"""
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<AttachedDocument xmlns="urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ParentDocumentID>FEL22775</cbc:ParentDocumentID>
  <cbc:IssueDate>2026-07-09</cbc:IssueDate>
  <cac:SenderParty>
    <cac:PartyTaxScheme>
      <cbc:RegistrationName>SOFTWARE EMPRESARIAL OCEANIC S.A.S</cbc:RegistrationName>
      <cbc:CompanyID schemeID="4" schemeName="31">901057473</cbc:CompanyID>
    </cac:PartyTaxScheme>
  </cac:SenderParty>
  <cac:Attachment>
    <cac:ExternalReference>
      <cbc:Description><![CDATA[{invoice_inner}]]></cbc:Description>
    </cac:ExternalReference>
  </cac:Attachment>
</AttachedDocument>
"""
    cab = obtener_datos_cabecera_xml(parsear_xml_a_dict(xml))
    assert cab["nit"] == "901057473"
    assert cab["tipo_identificacion_codigo"] == "31"
    assert cab["digito_verificacion"] == "4"
    assert "OCEANIC" in cab["nombre_tercero"].upper()
    assert "ALPES" in cab["direccion"].upper()
    assert cab["ciudad_codigo"] == "66001"
    assert "PEREIRA" in cab["ciudad_nombre"].upper()
    assert "oceanicsa.com" in cab["email"].lower()
    assert cab["actividad_economica"] == "6209"
    assert cab["nit_adquiriente"] == NIT_EMPRESA


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_crear_fc_desde_xml_usa_prefijo_erp_no_fel(mock_nit, admin):
    PeriodoFactory(anio=2026, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
    TipoDeIdentificacionFactory(codigo_dian="31", descripcion="NIT")
    TipoDeIdentificacionFactory(codigo_dian="13", descripcion="Cédula")
    DianTiposOperaciones.objects.create(
        codigo=DianTiposOperacionConstants.CODIGO_ESTANDAR,
        descripcion="Estándar",
        faclatam_id=10,
    )
    bodega = BodegaFactory(activo=True, prefijo="..")
    tipo_fc = TipoDocumentoFactory(
        codigo="FCP",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        afecta_inventario=False,
        es_documento_electronico=True,
        cab_req_forma_pago=TipoDocumentoConstants.CAB_REQ_NO,
        cab_req_tercero=TipoDocumentoConstants.CAB_REQ_SI_OPCIONAL,
        cab_req_dir_despacho=TipoDocumentoConstants.CAB_REQ_NO,
        cab_req_documento_externo=TipoDocumentoConstants.CAB_REQ_SI_OPCIONAL,
        cab_req_vendedor=TipoDocumentoConstants.CAB_REQ_NO,
        cab_req_operador_crediticio=TipoDocumentoConstants.CAB_REQ_OPERADOR_CREDITICIO_NO,
    )
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo_fc, bodega=bodega, consecutivo=10
    )

    archivo = SimpleUploadedFile(
        "fel.xml", XML_MINIMO.encode("utf-8"), content_type="application/xml"
    )
    result = DocumentoDesdeXmlService.crear_documento_desde_xml(
        user=admin,
        archivo=archivo,
        tipo_documento_id=tipo_fc.id,
        prefijo="..",
    )

    doc = Documento.objects.get(id=result["documento_id"])
    assert doc.prefijo == ".."
    assert doc.numero_documento >= 1
    assert doc.documento_externo == "FEL22775"
    assert "FEL" not in doc.prefijo
    assert result["documento_externo"] == "FEL22775"
    assert DocumentoElectronico.objects.filter(
        documento=doc,
        cufe="cufe-test-fel-22775",
        estado_envio=EstadoEnvioChoices.ENVIADO,
    ).exists()
    elec = DocumentoElectronico.objects.get(documento=doc)
    assert elec.fecha_hora_envio is not None
    tercero = doc.tercero
    assert tercero is not None
    assert tercero.identificacion == "901057473"
    assert (
        "PROVEEDOR" in (tercero.descripcion or "").upper()
        or "PROVEEDOR" in (tercero.nombre_1 or "").upper()
    )
    assert tercero.es_proveedor is True
