"""
Observación de ítem en descripción PDF carta (no en tirilla).
"""

# pylint: disable=protected-access

import pytest

from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.tests.factories import DocumentoFactory, DocumentoItemFactory
from ewoa.inventory.utils.documento_observacion_limits import (
    validar_longitud_observaciones_item_documento,
)


@pytest.mark.django_db
def test_impresion_carta_descripcion_incluye_observacion_item():
    documento = DocumentoFactory()
    item = DocumentoItemFactory(
        documento=documento,
        observaciones="Sin cebolla",
    )
    producto_nombre = item.producto.descripcion

    req = type("Req", (), {"user": None, "GET": {}})()
    ctx = DocumentoImpresionService._preparar_contexto(documento, req)
    assert ctx.get("formato", "carta") not in (
        "tirilla_pdf",
        "tirilla_impresora",
        "precuenta_pdf",
    )

    linea = next(i for i in ctx["items"] if getattr(i.get("producto"), "codigo", None))
    desc = linea["producto"].descripcion
    assert producto_nombre in desc
    assert "Sin cebolla" in desc
    assert " - " in desc


@pytest.mark.django_db
def test_impresion_tirilla_pdf_no_incluye_observacion_en_descripcion():
    documento = DocumentoFactory()
    item = DocumentoItemFactory(
        documento=documento,
        observaciones="No debe salir en tirilla",
    )
    producto_nombre = item.producto.descripcion

    req = type("Req", (), {"user": None, "GET": {"formato": "tirilla_pdf"}})()
    ctx = DocumentoImpresionService._preparar_contexto(documento, req)

    assert ctx["formato"] == "tirilla_pdf"
    assert ctx["items"][0]["producto"].descripcion == producto_nombre


@pytest.mark.django_db
def test_item_observacion_supera_limite_rechaza_creacion():
    from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError

    with pytest.raises(DocumentoItemCreateError):
        validar_longitud_observaciones_item_documento({"observaciones": "x" * 101})
