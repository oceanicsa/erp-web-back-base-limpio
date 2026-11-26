"""
Fixtures tienda virtual (tenant default en tests).
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.facturacion_qr.constants import ModoPublicacionChoices
from ewoa.facturacion_qr.models import FacturacionQrPublicToken
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_order_service import (
    FacturacionQrOrderService,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import OrigenChoices
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    NaturalezaChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.users.models import User

FQR_LINEA_PRODUCTO = (101, Decimal("1"), Decimal("15000"), None)


def _periodo_abierto_hoy() -> Periodo:
    hoy = date.today()
    periodo, _ = Periodo.objects.get_or_create(
        anio=hoy.year,
        mes=hoy.month,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    if periodo.estado != EstadoPeriodoChoices.ABIERTO:
        periodo.estado = EstadoPeriodoChoices.ABIERTO
        periodo.save(update_fields=["estado"])
    return periodo


def _tipo_documento_venta():
    suffix = uuid.uuid4().hex[:6]
    return TipoDocumentoFactory(
        codigo=(f"FTV{suffix}")[:20],
        descripcion=f"Venta tienda {suffix}",
        naturaleza=NaturalezaChoices.SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=False,
        activo=True,
        cab_req_forma_pago=0,
        cab_req_tercero=0,
        cab_req_dir_despacho=0,
        cab_req_patron_contable=0,
        cab_req_documento_externo=0,
        cab_req_vendedor=0,
        cab_req_inc_bolsa=0,
        cab_req_flete=0,
        cab_req_orden_de_compra=0,
        cab_req_contrato=0,
        cab_req_observacion=0,
        cab_req_operador_crediticio=0,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        det_req_descuento_dinero=CabReqTipoDocumentoChoices.SI_OPCIONAL,
    )


def _setup_bodega_y_tipo():
    _periodo_abierto_hoy()
    prefijo = f"T{uuid.uuid4().hex[:3]}".upper()[:5]
    bodega = BodegaFactory(prefijo=prefijo, activo=True)
    tipo_doc = _tipo_documento_venta()
    TipoDocumentoConsecutivo.objects.update_or_create(
        tipo_documento=tipo_doc,
        bodega=bodega,
        defaults={"consecutivo": 0},
    )
    return bodega, tipo_doc


def _user_tienda(user: User, empresa_id: int) -> User:
    user.empresa_id = empresa_id
    user.is_superuser = True
    user.save(update_fields=["empresa_id", "is_superuser"])
    return user


def _patch_linea_pedido(monkeypatch, documento):
    def _fake_validate(_cls, _line):
        return FQR_LINEA_PRODUCTO

    monkeypatch.setattr(
        FacturacionQrOrderService,
        "_validate_producto_line",
        classmethod(_fake_validate),
    )

    def _fake_create_item(_actor, _payload):
        return {"data": {"id": documento.id}}

    monkeypatch.setattr(
        PosItemDocumentoService,
        "create_item_documento",
        _fake_create_item,
    )


@pytest.fixture(autouse=True)
def fqr_bind_tenant_default(monkeypatch):
    monkeypatch.setattr(
        "ewoa.pos_qr.services.tenant_context.bind_tenant_context_for_empresa",
        lambda _empresa: "default",
    )
    monkeypatch.setattr(
        "ewoa.core.services.company_db_resolver.CompanyDbResolver.resolve_company_db",
        classmethod(lambda cls, company_id: "default"),
    )


@pytest.fixture
def fqr_tienda(user, monkeypatch):
    empresa = SuscriptorEmpresaFactory()
    _user_tienda(user, empresa.id)
    bodega, tipo_doc = _setup_bodega_y_tipo()
    forma = FormaDePagoFactory(descripcion="Wompi TV", activo=True, para_ventas=True)
    monkeypatch.setattr(
        "ewoa.facturacion_qr.services.facturacion_qr_config_service."
        "is_pasarela_wompi_lista",
        lambda: True,
    )
    monkeypatch.setattr(
        "ewoa.facturacion_qr.services.facturacion_qr_order_service."
        "assert_pasarela_lista_si_pago_obligatorio",
        lambda: None,
    )
    FacturacionQrConfigService.guardar(
        user,
        {
            "modo": ModoPublicacionChoices.TIENDA,
            "bodega_id": bodega.id,
            "tipo_documento_id": tipo_doc.id,
            "forma_pago_id": forma.id,
        },
    )
    token_row = FacturacionQrPublicToken.objects.filter(is_active=True).first()
    assert token_row is not None
    return SimpleNamespace(
        empresa=empresa,
        user=user,
        token=token_row.token,
        bodega=bodega,
        tipo_doc=tipo_doc,
        producto_id=FQR_LINEA_PRODUCTO[0],
        forma=forma,
    )


@pytest.fixture
def fqr_catalogo(user, monkeypatch):
    empresa = SuscriptorEmpresaFactory()
    _user_tienda(user, empresa.id)
    bodega, _tipo_doc = _setup_bodega_y_tipo()
    monkeypatch.setattr(
        "ewoa.facturacion_qr.services.facturacion_qr_config_service."
        "is_pasarela_wompi_lista",
        lambda: True,
    )
    FacturacionQrConfigService.guardar(
        user,
        {
            "modo": ModoPublicacionChoices.CATALOGO,
            "bodega_id": bodega.id,
        },
    )
    token_row = FacturacionQrPublicToken.objects.filter(is_active=True).first()
    assert token_row is not None
    return SimpleNamespace(
        empresa=empresa,
        token=token_row.token,
        producto_id=FQR_LINEA_PRODUCTO[0],
    )


@pytest.fixture
def fqr_documento_abierto(fqr_tienda):
    return DocumentoFactory(
        mesa=None,
        facturacion_qr_public_token=fqr_tienda.token,
        origen=OrigenChoices.TIENDA_VIRTUAL,
        tipo_de_documento=fqr_tienda.tipo_doc,
        qr_awaiting_payment=False,
        qr_pagado=False,
    )


@pytest.fixture
def fqr_pedido(fqr_tienda, fqr_documento_abierto, monkeypatch):
    _patch_linea_pedido(monkeypatch, fqr_documento_abierto)
    return FacturacionQrOrderService.create_order(
        fqr_tienda.token,
        {"items": [{"producto_id": fqr_tienda.producto_id, "cantidad": "1"}]},
    )
