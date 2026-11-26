"""
Pago/recibo tienda virtual (mesa_id=0, token FQR).
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.utils import timezone

from ewoa.common.models.tercero import TerceroEmail
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.facturacion_qr.services.facturacion_qr_pago_service import (
    FacturacionQrPagoService,
)
from ewoa.inventory.models.documentos import EstadoEdicionChoices, OrigenChoices
from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.pos_qr.errors.errores_qr_pago import QrPagoValidationError
from ewoa.pos_qr.models.qr_pago_wompi import QrPagoWompi, QrPagoWompiEstadoChoices

RUTA_FQR_RESOLVE = (
    "ewoa.facturacion_qr.services.facturacion_qr_pago_service."
    "FacturacionQrTokenResolver.resolve"
)


@pytest.fixture
def fqr_session():
    empresa = SuscriptorEmpresaFactory(razon_social="Tienda Demo SA")
    return SimpleNamespace(
        token="tok-fqr-1",
        empresa_id=empresa.id,
        empresa=empresa,
        bodega_id=1,
        modo="tienda",
    )


@pytest.fixture
def fqr_document(fqr_session):
    return DocumentoFactory(
        mesa=None,
        facturacion_qr_public_token=fqr_session.token,
        origen=OrigenChoices.TIENDA_VIRTUAL,
        observaciones="pedido web",
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
        qr_pagado=False,
        qr_awaiting_payment=True,
    )


@pytest.mark.django_db
def test_consultar_recibo_tienda_exige_pago(fqr_session, fqr_document):
    with patch(RUTA_FQR_RESOLVE, return_value=fqr_session):
        with pytest.raises(QrPagoValidationError):
            FacturacionQrPagoService.consultar_recibo(
                fqr_session.token, fqr_document.id
            )


@pytest.mark.django_db
def test_consultar_recibo_tienda_ok(fqr_session, fqr_document):
    tercero = fqr_document.tercero
    tipo = tercero.tipo_identificacion
    tipo.requiere_nombre_completo = True
    tipo.save(update_fields=["requiere_nombre_completo"])
    tercero.nombre_1 = "Laura"
    tercero.naturaleza_juridica = "N"
    tercero.save()
    TerceroEmail.objects.create(
        tercero=tercero,
        email="laura.gomez@correo.com",
        envio_factura_electronica=True,
    )
    fqr_document.prefijo = "FE"
    fqr_document.numero_documento = 10482
    fqr_document.despacho_direccion = "Cra. 43A # 1-50, apto 402"
    fqr_document.qr_pagado = True
    fqr_document.save(
        update_fields=[
            "prefijo",
            "numero_documento",
            "despacho_direccion",
            "qr_pagado",
        ]
    )
    fqr_session.empresa.telefono = ""
    QrPagoWompi.objects.create(
        token=fqr_session.token,
        mesa_id=0,
        documento=fqr_document,
        referencia="FQR-1-recibo",
        estado=QrPagoWompiEstadoChoices.APROBADO,
        amount_in_cents=10000,
        aprobado_en=timezone.now(),
        wompi_transaction_id="tx-fqr-1",
    )
    with patch(RUTA_FQR_RESOLVE, return_value=fqr_session):
        result = FacturacionQrPagoService.consultar_recibo(
            fqr_session.token, fqr_document.id
        )
    data = result["data"]
    assert data["documento_id"] == fqr_document.id
    assert data["mesa_nombre"] == "Tienda Demo SA"
    assert data["referencia"] == "FQR-1-recibo"
    assert data["numero_visible"] == "FE-10482"
    assert data["cliente_nombre"] == "Laura"
    assert data["cliente_correo"] == "laura.gomez@correo.com"
    assert data["direccion"] == "Cra. 43A # 1-50, apto 402"
    assert data["whatsapp_url"] is None

    fqr_session.empresa.telefono = "300 123 4567"
    with patch(RUTA_FQR_RESOLVE, return_value=fqr_session):
        con_telefono = FacturacionQrPagoService.consultar_recibo(
            fqr_session.token, fqr_document.id
        )
    assert con_telefono["data"]["whatsapp_url"] == "https://wa.me/573001234567"
