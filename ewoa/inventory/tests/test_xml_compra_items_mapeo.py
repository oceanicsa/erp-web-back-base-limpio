"""Tests — ítems XML compra, NIT adquiriente, mapeo y preview."""

import io
from io import BytesIO
from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TipoDeIdentificacionFactory
from ewoa.inventory.constants.documento_constants import DianTiposOperacionConstants
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.producto_tercero_mapeo import ProductoTerceroMapeo
from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones
from ewoa.inventory.models.tipo_documento import TipoDocumentoConsecutivo
from ewoa.inventory.services.documento_desde_xml_service import (
    VALIDAR_NIT_ADQUIRIENTE_COMPRA_D8,
    DocumentoDesdeXmlError,
    DocumentoDesdeXmlService,
)
from ewoa.inventory.services.producto_tercero_mapeo_service import (
    ProductoTerceroMapeoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.utils.xml_cabecera import (
    extraer_xml_desde_archivo,
    obtener_datos_cabecera_xml,
    parsear_xml_a_dict,
)
from ewoa.inventory.utils.xml_items import obtener_items_factura_xml

pytestmark = pytest.mark.django_db

NIT_EMPRESA = "900123456"
NIT_PROVEEDOR = "901057473"

INVOICE_CON_ITEMS = f"""<?xml version="1.0" encoding="UTF-8"?>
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
        <cbc:CompanyID schemeID="4" schemeName="31">{NIT_PROVEEDOR}</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>
    <cac:Party>
      <cac:PartyTaxScheme>
        <cbc:RegistrationName>EMPRESA TEST SAS</cbc:RegistrationName>
        <cbc:CompanyID schemeName="31">{NIT_EMPRESA}</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingCustomerParty>
  <cac:InvoiceLine>
    <cbc:ID>1</cbc:ID>
    <cbc:InvoicedQuantity unitCode="EA">2.000000</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="COP">20000.00</cbc:LineExtensionAmount>
    <cac:TaxTotal>
      <cbc:TaxAmount currencyID="COP">3800.00</cbc:TaxAmount>
      <cac:TaxSubtotal>
        <cbc:TaxableAmount currencyID="COP">20000.00</cbc:TaxableAmount>
        <cbc:TaxAmount currencyID="COP">3800.00</cbc:TaxAmount>
        <cac:TaxCategory>
          <cbc:Percent>19.00</cbc:Percent>
          <cac:TaxScheme>
            <cbc:ID>01</cbc:ID>
            <cbc:Name>IVA</cbc:Name>
          </cac:TaxScheme>
        </cac:TaxCategory>
      </cac:TaxSubtotal>
    </cac:TaxTotal>
    <cac:Item>
      <cbc:Description>Producto demo A</cbc:Description>
      <cac:SellersItemIdentification>
        <cbc:ID>ABC-001</cbc:ID>
      </cac:SellersItemIdentification>
    </cac:Item>
    <cac:Price>
      <cbc:PriceAmount currencyID="COP">10000.00</cbc:PriceAmount>
      <cbc:BaseQuantity unitCode="EA">1.000000</cbc:BaseQuantity>
    </cac:Price>
  </cac:InvoiceLine>
  <cac:InvoiceLine>
    <cbc:ID>2</cbc:ID>
    <cbc:InvoicedQuantity unitCode="EA">1.000000</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="COP">5000.00</cbc:LineExtensionAmount>
    <cac:Item>
      <cbc:Description>Producto sin codigo</cbc:Description>
    </cac:Item>
    <cac:Price>
      <cbc:PriceAmount currencyID="COP">5000.00</cbc:PriceAmount>
    </cac:Price>
  </cac:InvoiceLine>
</Invoice>"""

XML_ATTACHED_CON_ITEMS = f"""<?xml version="1.0" encoding="UTF-8"?>
<AttachedDocument xmlns="urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ParentDocumentID>FEL22775</cbc:ParentDocumentID>
  <cbc:IssueDate>2026-07-09</cbc:IssueDate>
  <cac:SenderParty>
    <cac:PartyTaxScheme>
      <cbc:RegistrationName>PROVEEDOR DEMO SAS</cbc:RegistrationName>
      <cbc:CompanyID>{NIT_PROVEEDOR}</cbc:CompanyID>
    </cac:PartyTaxScheme>
  </cac:SenderParty>
  <cac:ParentDocumentLineReference>
    <cac:DocumentReference>
      <cbc:UUID>cufe-test-fel-22775</cbc:UUID>
    </cac:DocumentReference>
  </cac:ParentDocumentLineReference>
  <cac:Attachment>
    <cac:ExternalReference>
      <cbc:Description><![CDATA[{INVOICE_CON_ITEMS}]]></cbc:Description>
    </cac:ExternalReference>
  </cac:Attachment>
</AttachedDocument>
"""


def _archivo(xml: str = XML_ATTACHED_CON_ITEMS) -> SimpleUploadedFile:
    return SimpleUploadedFile(
        "fel.xml", xml.encode("utf-8"), content_type="application/xml"
    )


def _setup_fc_basico():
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
    return tipo_fc, bodega


def test_extrae_nit_adquiriente_e_items_desde_attached():
    data = parsear_xml_a_dict(XML_ATTACHED_CON_ITEMS)
    cab = obtener_datos_cabecera_xml(data)
    assert cab["nit"] == NIT_PROVEEDOR
    assert cab["nit_adquiriente"] == NIT_EMPRESA
    items = obtener_items_factura_xml(data)
    assert len(items) == 2
    assert items[0]["codigo_producto_proveedor"] == "ABC001"
    assert items[0]["descripcion"] == "Producto demo A"
    assert items[0]["cantidad"] == "2"
    assert items[0]["precio_unitario"] == "10000"
    assert items[0]["unidad_medida"] == "EA"
    assert items[0]["impuestos"][0]["codigo"] == "01"
    assert items[0]["impuestos"][0]["porcentaje"] == "19"
    assert items[1]["codigo_producto_proveedor"] == ""


def test_prioriza_standard_sobre_sellers_item_identification():
    xml = INVOICE_CON_ITEMS.replace(
        "<cac:SellersItemIdentification>",
        "<cac:StandardItemIdentification>"
        "<cbc:ID schemeID='999'>STD-999</cbc:ID>"
        "</cac:StandardItemIdentification>"
        "<cac:SellersItemIdentification>",
        1,
    )
    data = parsear_xml_a_dict(xml)
    items = obtener_items_factura_xml(data)
    assert items[0]["codigo_producto_proveedor"] == "STD-999"


def test_items_desde_zip_attached_document():
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("factura.xml", XML_ATTACHED_CON_ITEMS.encode("utf-8"))
    archivo = SimpleUploadedFile("factura.zip", buf.getvalue())
    xml_str, nombre = extraer_xml_desde_archivo(archivo)
    assert nombre == "factura.xml"
    data = parsear_xml_a_dict(xml_str)
    items = obtener_items_factura_xml(data)
    assert len(items) == 2
    assert items[0]["codigo_producto_proveedor"] == "ABC001"


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
@pytest.mark.skipif(
    not VALIDAR_NIT_ADQUIRIENTE_COMPRA_D8,
    reason="D8 desactivado temporalmente para pruebas XML",
)
def test_crear_fc_rechaza_nit_adquiriente_distinto(mock_nit, admin):
    tipo_fc, _ = _setup_fc_basico()
    xml_malo = XML_ATTACHED_CON_ITEMS.replace(NIT_EMPRESA, "800999888")
    with pytest.raises(DocumentoDesdeXmlError, match="adquiriente"):
        DocumentoDesdeXmlService.crear_documento_desde_xml(
            user=admin,
            archivo=_archivo(xml_malo),
            tipo_documento_id=tipo_fc.id,
            prefijo="..",
        )


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_crear_fc_desde_xml_con_adquiriente_ok(mock_nit, admin):
    tipo_fc, _ = _setup_fc_basico()
    result = DocumentoDesdeXmlService.crear_documento_desde_xml(
        user=admin,
        archivo=_archivo(),
        tipo_documento_id=tipo_fc.id,
        prefijo="..",
    )
    doc = Documento.objects.get(id=result["documento_id"])
    assert doc.documento_externo == "FEL22775"
    assert doc.prefijo == ".."


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_preview_xml_compra_items_pendientes_e_identificados(mock_nit, admin):
    TipoDeIdentificacionFactory(codigo_dian="31", descripcion="NIT")
    TipoDeIdentificacionFactory(codigo_dian="13", descripcion="Cédula")
    producto = ProductoFactory(activo=True)

    preview1 = DocumentoDesdeXmlService.procesar_xml_compra(
        user=admin, archivo=_archivo()
    )
    assert preview1["nit_adquiriente_ok"] is True
    assert preview1["resumen"]["total_items"] == 2
    assert preview1["resumen"]["pendientes"] == 2
    assert preview1["items"][0]["estado"] == "pendiente"
    tercero_id = preview1["tercero"]["id"]

    ProductoTerceroMapeoService.guardar_mapeo(
        admin,
        tercero_id=tercero_id,
        codigo_producto_proveedor="ABC001",
        producto_id=producto.id,
    )
    assert ProductoTerceroMapeo.objects.filter(
        tercero_id=tercero_id, codigo_producto_proveedor="ABC001"
    ).exists()

    preview2 = DocumentoDesdeXmlService.procesar_xml_compra(
        user=admin, archivo=_archivo()
    )
    assert preview2["items"][0]["estado"] == "identificado"
    assert preview2["items"][0]["producto"]["id"] == producto.id
    assert preview2["items"][1]["estado"] == "pendiente"
    assert preview2["resumen"]["identificados"] == 1
    assert preview2["resumen"]["pendientes"] == 1


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_confirmar_xml_compra_crea_cabecera_e_items(mock_nit, admin):
    from ewoa.inventory.models.documentos import DocumentoItem

    tipo_fc, _ = _setup_fc_basico()
    prod_a = ProductoFactory(activo=True)
    prod_b = ProductoFactory(activo=True)

    result = DocumentoDesdeXmlService.confirmar_xml_compra(
        user=admin,
        archivo=_archivo(),
        tipo_documento_id=tipo_fc.id,
        prefijo="..",
        overrides=[
            {"codigo_producto_proveedor": "ABC001", "producto_id": prod_a.id},
            {"linea": 2, "producto_id": prod_b.id},
        ],
    )

    doc = Documento.objects.get(id=result["documento_id"])
    assert doc.documento_externo == "FEL22775"
    assert result["items_count"] == 2
    items = list(DocumentoItem.objects.filter(documento=doc).order_by("numero_item"))
    assert len(items) == 2
    assert {i.producto_id for i in items} == {prod_a.id, prod_b.id}
    assert items[0].costo_unitario > 0
    assert ProductoTerceroMapeo.objects.filter(
        codigo_producto_proveedor="ABC001", producto=prod_a
    ).exists()


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_confirmar_xml_compra_falla_si_faltan_mapeos(mock_nit, admin):
    tipo_fc, _ = _setup_fc_basico()
    with pytest.raises(DocumentoDesdeXmlError, match="No hay ítems con producto ERP"):
        DocumentoDesdeXmlService.confirmar_xml_compra(
            user=admin,
            archivo=_archivo(),
            tipo_documento_id=tipo_fc.id,
            prefijo="..",
        )


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_confirmar_xml_compra_parcial_solo_items_identificados(mock_nit, admin):
    """Se puede crear la FC con un subconjunto de líneas del XML."""
    from ewoa.inventory.models.documentos import DocumentoItem

    tipo_fc, _ = _setup_fc_basico()
    prod_a = ProductoFactory(activo=True)
    result = DocumentoDesdeXmlService.confirmar_xml_compra(
        user=admin,
        archivo=_archivo(),
        tipo_documento_id=tipo_fc.id,
        prefijo="..",
        overrides=[
            {"codigo_producto_proveedor": "ABC001", "producto_id": prod_a.id},
        ],
    )
    assert result["items_count"] == 1
    assert (
        DocumentoItem.objects.filter(documento_id=result["documento_id"]).count() == 1
    )


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_importar_items_xml_a_fc_existente(mock_nit, admin):
    from ewoa.inventory.models.documentos import DocumentoItem

    tipo_fc, _ = _setup_fc_basico()
    # Cabecera sola primero
    cab = DocumentoDesdeXmlService.crear_documento_desde_xml(
        user=admin,
        archivo=_archivo(),
        tipo_documento_id=tipo_fc.id,
        prefijo="..",
    )
    doc_id = cab["documento_id"]
    assert DocumentoItem.objects.filter(documento_id=doc_id).count() == 0

    prod_a = ProductoFactory(activo=True)
    prod_b = ProductoFactory(activo=True)
    result = DocumentoDesdeXmlService.importar_items_xml_a_documento(
        user=admin,
        documento_id=doc_id,
        archivo=_archivo(),
        overrides=[
            {"codigo_producto_proveedor": "ABC001", "producto_id": prod_a.id},
            {"linea": 2, "producto_id": prod_b.id},
        ],
    )
    assert result["items_count"] == 2
    assert DocumentoItem.objects.filter(documento_id=doc_id).count() == 2


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_importar_items_incremental_omite_ya_en_documento(mock_nit, admin):
    """Reimportar XML solo agrega productos que aún no están en la FC."""
    from ewoa.inventory.models.documentos import DocumentoItem

    tipo_fc, _ = _setup_fc_basico()
    cab = DocumentoDesdeXmlService.crear_documento_desde_xml(
        user=admin,
        archivo=_archivo(),
        tipo_documento_id=tipo_fc.id,
        prefijo="..",
    )
    doc_id = cab["documento_id"]
    prod_a = ProductoFactory(activo=True)
    prod_b = ProductoFactory(activo=True)
    DocumentoDesdeXmlService.importar_items_xml_a_documento(
        user=admin,
        documento_id=doc_id,
        archivo=_archivo(),
        overrides=[
            {"codigo_producto_proveedor": "ABC001", "producto_id": prod_a.id},
        ],
    )
    assert DocumentoItem.objects.filter(documento_id=doc_id).count() == 1

    result = DocumentoDesdeXmlService.importar_items_xml_a_documento(
        user=admin,
        documento_id=doc_id,
        archivo=_archivo(),
        overrides=[
            {"codigo_producto_proveedor": "ABC001", "producto_id": prod_a.id},
            {"linea": 2, "producto_id": prod_b.id},
        ],
    )
    assert result["items_count"] == 1
    assert DocumentoItem.objects.filter(documento_id=doc_id).count() == 2

    # Si se elimina el primero, al reimportar vuelve a estar disponible
    DocumentoItem.objects.filter(documento_id=doc_id, producto_id=prod_a.id).delete()
    result2 = DocumentoDesdeXmlService.importar_items_xml_a_documento(
        user=admin,
        documento_id=doc_id,
        archivo=_archivo(),
        overrides=[
            {"codigo_producto_proveedor": "ABC001", "producto_id": prod_a.id},
            {"linea": 2, "producto_id": prod_b.id},
        ],
    )
    assert result2["items_count"] == 1
    assert DocumentoItem.objects.filter(documento_id=doc_id).count() == 2


@patch(
    "ewoa.inventory.services.documento_desde_xml_service.obtener_nit_empresa",
    return_value=NIT_EMPRESA,
)
def test_importar_items_rechaza_numero_factura_distinto(mock_nit, admin):
    tipo_fc, _ = _setup_fc_basico()
    cab = DocumentoDesdeXmlService.crear_documento_desde_xml(
        user=admin,
        archivo=_archivo(),
        tipo_documento_id=tipo_fc.id,
        prefijo="..",
    )
    xml_otro = XML_ATTACHED_CON_ITEMS.replace("FEL22775", "OTRA-999")
    with pytest.raises(DocumentoDesdeXmlError, match="número de factura"):
        DocumentoDesdeXmlService.importar_items_xml_a_documento(
            user=admin,
            documento_id=cab["documento_id"],
            archivo=_archivo(xml_otro),
            overrides=[{"linea": 1, "producto_id": ProductoFactory(activo=True).id}],
        )


def test_extrae_nit_con_party_tax_scheme_repetido():
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>FE-1</cbc:ID>
  <cac:AccountingSupplierParty>
    <cac:Party>
      <cac:PartyTaxScheme>
        <cbc:RegistrationName>Sin NIT</cbc:RegistrationName>
      </cac:PartyTaxScheme>
      <cac:PartyTaxScheme>
        <cbc:RegistrationName>PROVEEDOR LISTA SAS</cbc:RegistrationName>
        <cbc:CompanyID schemeName="31">{NIT_PROVEEDOR}</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>
    <cac:Party>
      <cac:PartyTaxScheme>
        <cbc:CompanyID schemeName="31">{NIT_EMPRESA}</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingCustomerParty>
</Invoice>"""
    data = parsear_xml_a_dict(xml)
    cab = obtener_datos_cabecera_xml(data)
    assert cab["nit"] == NIT_PROVEEDOR
    assert cab["nit_adquiriente"] == NIT_EMPRESA
