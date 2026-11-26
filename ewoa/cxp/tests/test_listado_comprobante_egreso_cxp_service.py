from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import (
    DocumentoCxp,
    EgresoCuentaBancaria,
    EgresoObligacionPagada,
    EgresoPago,
)
from ewoa.cxp.services.listado_comprobante_egreso_cxp_service import (
    ListadoComprobanteEgresoCxpService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant_view(user):
    perm = Permission.objects.get(
        codename="view_egresopago",
        content_type__app_label="cxp",
        content_type__model="egresopago",
    )
    user.user_permissions.add(perm)


def _setup_data():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="BG")
    forma = FormaDePagoFactory()
    tipo = TipoDocumentoFactory()
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FC",
        numero_documento=12,
        forma_de_pago=forma,
        tipo_de_documento=tipo,
        anulado=False,
    )
    doc_cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 20),
        valor_obligacion=Decimal("100"),
        saldo=Decimal("100"),
    )
    banco = BancoCaja.objects.create(descripcion="Banco t", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="9999", activo=True
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=1,
        fecha=date(2026, 4, 10),
        tercero=tercero,
        descripcion="Pago",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=UserFactory(),
    )
    EgresoCuentaBancaria.objects.create(
        egreso_pago=egreso, cuenta_bancaria_caja=cuenta, valor_pagado=Decimal("100")
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("100"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )


@pytest.mark.django_db
def test_listado_requiere_permiso():
    user = UserFactory()
    rf = APIRequestFactory()
    req = rf.get(
        "/api/cxp/comprobante-egreso/listado",
        {
            "tipo_documento": "comprobante-egreso",
            "fecha_inicial": "2026-04-01",
            "fecha_final": "2026-04-30",
            "presentacion": "relacion",
        },
    )
    req.user = user
    with pytest.raises(CxpError) as exc:
        ListadoComprobanteEgresoCxpService.generar_pdf(req)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_001"


@pytest.mark.django_db
def test_listado_rechaza_presentacion_invalida():
    user = UserFactory()
    _grant_view(user)
    rf = APIRequestFactory()
    req = rf.get(
        "/api/cxp/comprobante-egreso/listado",
        {
            "tipo_documento": "comprobante-egreso",
            "fecha_inicial": "2026-04-01",
            "fecha_final": "2026-04-30",
            "presentacion": "foo",
        },
    )
    req.user = user
    with pytest.raises(CxpError) as exc:
        ListadoComprobanteEgresoCxpService.generar_pdf(req)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_006"


@pytest.mark.django_db
def test_listado_relacion_ok_devuelve_pdf():
    user = UserFactory()
    _grant_view(user)
    _setup_data()
    rf = APIRequestFactory()
    req = rf.get(
        "/api/cxp/comprobante-egreso/listado",
        {
            "tipo_documento": "comprobante-egreso",
            "fecha_inicial": "2026-04-01",
            "fecha_final": "2026-04-30",
            "presentacion": "relacion",
        },
    )
    req.user = user
    with patch(
        "ewoa.cxp.services.listado_comprobante_egreso_cxp_service.HTML.write_pdf",
        return_value=b"%PDF-1.4 test",
    ):
        resp = ListadoComprobanteEgresoCxpService.generar_pdf(req)
    assert resp["Content-Type"] == "application/pdf"
