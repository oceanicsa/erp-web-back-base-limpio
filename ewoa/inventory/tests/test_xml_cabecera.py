"""Tests — utilidades de parseo XML UBL."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from ewoa.inventory.utils.xml_cabecera import (
    extraer_xml_desde_archivo,
    parsear_xml_a_dict,
)


def test_parsear_xml_malformado_lanza_value_error():
    with pytest.raises(ValueError, match="no está bien formado"):
        parsear_xml_a_dict("<Invoice><Broken>")


def test_parsear_xml_con_bom_y_basura_previa():
    xml = (
        "\ufeffbasura<<<\x00"
        '<?xml version="1.0"?><Invoice>'
        "<cbc:ID>FE123</cbc:ID>"
        "</Invoice>"
    )
    data = parsear_xml_a_dict(xml)
    assert "Invoice" in data


def test_extraer_xml_rechaza_archivo_demasiado_grande():
    from ewoa.inventory.utils import xml_cabecera

    original = xml_cabecera.MAX_XML_UPLOAD_BYTES
    xml_cabecera.MAX_XML_UPLOAD_BYTES = 32
    try:
        archivo = SimpleUploadedFile(
            "grande.xml", b"<Invoice>" + b"x" * 64 + b"</Invoice>"
        )
        with pytest.raises(ValueError, match="tamaño máximo"):
            extraer_xml_desde_archivo(archivo)
    finally:
        xml_cabecera.MAX_XML_UPLOAD_BYTES = original


def test_extraer_xml_detecta_zip_aunque_extension_sea_xml():
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "doc.xml",
            b'<?xml version="1.0"?><Invoice><cbc:ID>1</cbc:ID></Invoice>',
        )
    archivo = SimpleUploadedFile("factura.xml", buf.getvalue())
    xml_str, nombre = extraer_xml_desde_archivo(archivo)
    assert nombre == "doc.xml"
    assert "<Invoice>" in xml_str
