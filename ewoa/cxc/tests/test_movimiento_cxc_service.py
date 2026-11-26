from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import Permission
from django.http import QueryDict

from ewoa.common.tests.factories import CiudadFactory, TerceroFactory, VendedoresFactory
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import DocumentoCxc
from ewoa.cxc.services.movimiento_cxc_service import MovimientoCxcService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices, EstadoPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant_view_documento(user):
    perm = Permission.objects.get(
        codename="view_documento",
        content_type__app_label="inventory",
        content_type__model="documento",
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_consultar_movimiento_requiere_fechas():
    user = UserFactory()
    _grant_view_documento(user)
    with pytest.raises(CxcCatalogoError) as exc:
        MovimientoCxcService.consultar(user, QueryDict(""))
    assert exc.value.detail["errors"][0]["field"] == "fecha_inicial"


@pytest.mark.django_db
def test_consultar_movimiento_filtra_por_modo_prefijo_y_tipo_documento():
    user = UserFactory()
    _grant_view_documento(user)
    bodega = BodegaFactory(prefijo="PRU")
    vendedor = VendedoresFactory(nombre="Vendedor demo")
    ciudad = CiudadFactory(descripcion="Bogotá")
    tercero = TerceroFactory(ciudad=ciudad, vendedor=vendedor)
    forma_pago = FormaDePagoFactory(descripcion="Crédito")

    tipo_fv = TipoDocumentoFactory(
        codigo="FV",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    tipo_nc = TipoDocumentoFactory(
        codigo="NC",
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    )

    doc_fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        vendedor=vendedor,
        forma_de_pago=forma_pago,
        prefijo=bodega.prefijo,
        numero_documento=1001,
        fecha=date(2026, 1, 10),
        anulado=False,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
    )
    DocumentoCxc.objects.create(
        documento=doc_fv,
        forma_de_pago=forma_pago,
        fecha_vencimiento=date(2026, 1, 31),
        valor_factura=Decimal("500000"),
        saldo=Decimal("500000"),
    )

    doc_nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        tercero=tercero,
        vendedor=vendedor,
        forma_de_pago=forma_pago,
        prefijo=bodega.prefijo,
        numero_documento=2001,
        fecha=date(2026, 1, 12),
        anulado=False,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
    )
    DocumentoCxc.objects.create(
        documento=doc_nc,
        forma_de_pago=forma_pago,
        fecha_vencimiento=date(2026, 1, 30),
        valor_factura=Decimal("100000"),
        saldo=Decimal("100000"),
    )

    qp = QueryDict(
        "fecha_inicial=2026-01-01&fecha_final=2026-01-31"
        "&prefijos=PRU&mostrar_facturas=true&mostrar_notas_credito=false&modo=cartera"
    )
    out = MovimientoCxcService.consultar(user, qp)

    assert out["message"] == "Movimiento Cartera"
    assert len(out["data"]) == 1
    assert out["data"][0]["numero_factura"] == "PRU-1001"
    assert out["data"][0]["tipo"] == "FV"


@pytest.mark.django_db
def test_consultar_movimiento_historico_incluye_documento_con_saldo_cero():
    user = UserFactory()
    _grant_view_documento(user)
    bodega = BodegaFactory(prefijo="HIS")
    vendedor = VendedoresFactory()
    tercero = TerceroFactory(vendedor=vendedor)
    forma_pago = FormaDePagoFactory(descripcion="Contado")
    tipo_fv = TipoDocumentoFactory(
        codigo="FV",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )

    doc_pagada = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        vendedor=vendedor,
        forma_de_pago=forma_pago,
        prefijo=bodega.prefijo,
        numero_documento=3001,
        fecha=date(2026, 2, 1),
        anulado=False,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.PAGADO,
    )
    DocumentoCxc.objects.create(
        documento=doc_pagada,
        forma_de_pago=forma_pago,
        fecha_vencimiento=date(2026, 2, 15),
        valor_factura=Decimal("80000"),
        saldo=Decimal("0"),
    )

    doc_anulada = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        vendedor=vendedor,
        forma_de_pago=forma_pago,
        prefijo=bodega.prefijo,
        numero_documento=3002,
        fecha=date(2026, 2, 2),
        anulado=True,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    DocumentoCxc.objects.create(
        documento=doc_anulada,
        forma_de_pago=forma_pago,
        fecha_vencimiento=date(2026, 2, 20),
        valor_factura=Decimal("90000"),
        saldo=Decimal("90000"),
    )

    qp = QueryDict(
        "fecha_inicial=2026-02-01&fecha_final=2026-02-28"
        "&prefijos=HIS&numero=3001&modo=historico"
    )
    out = MovimientoCxcService.consultar(user, qp)

    assert len(out["data"]) == 1
    assert out["data"][0]["numero_factura"] == "HIS-3001"
    assert out["data"][0]["saldo"] == Decimal("0")


@pytest.mark.django_db
@patch("ewoa.cxc.services.movimiento_cxc_service.HTML")
@patch(
    "ewoa.cxc.services.movimiento_cxc_service.DocumentoImpresionService.get_logo",
    return_value="logo_b64",
)
@patch(
    "ewoa.cxc.services.movimiento_cxc_service.DocumentoImpresionService.get_datos_empresa",
    return_value={"razon_social": "Empresa Demo", "nit": "900123123"},
)
def test_pdf_movimiento_relacion_tipo_devuelve_pdf(
    _mock_empresa,
    _mock_logo,
    mock_html_cls,
):
    user = UserFactory()
    _grant_view_documento(user)
    bodega = BodegaFactory(prefijo="PDF")
    vendedor = VendedoresFactory()
    tercero = TerceroFactory(vendedor=vendedor)
    forma_pago = FormaDePagoFactory()
    tipo_fv = TipoDocumentoFactory(
        codigo="FV",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )

    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        vendedor=vendedor,
        forma_de_pago=forma_pago,
        prefijo=bodega.prefijo,
        numero_documento=9001,
        fecha=date(2026, 3, 5),
        anulado=False,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=forma_pago,
        fecha_vencimiento=date(2026, 3, 30),
        valor_factura=Decimal("120000"),
        saldo=Decimal("120000"),
    )

    html_inst = MagicMock()
    html_inst.write_pdf.return_value = b"%PDF-1.4 demo"
    mock_html_cls.return_value = html_inst

    request = SimpleNamespace(
        user=user,
        query_params=QueryDict(
            "fecha_inicial=2026-03-01&fecha_final=2026-03-31&modo=historico"
        ),
    )
    response = MovimientoCxcService.generar_pdf_relacion_tipo(request)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    html_inst.write_pdf.assert_called_once()
