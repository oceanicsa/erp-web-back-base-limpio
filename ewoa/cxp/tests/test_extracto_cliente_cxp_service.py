from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import DocumentoCxp, EgresoObligacionPagada, EgresoPago, SaldoCxp
from ewoa.cxp.services.extracto_cliente_cxp_service import ExtractoClienteCxpService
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


def _setup_base():
    PeriodoFactory(anio=2026, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="BG")
    forma = FormaDePagoFactory()
    tipo = TipoDocumentoFactory(codigo="FC")
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="BG",
        numero_documento=10,
        forma_de_pago=forma,
        tipo_de_documento=tipo,
        anulado=False,
    )
    cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 25),
        valor_obligacion=Decimal("1000"),
        saldo=Decimal("700"),
    )
    SaldoCxp.objects.create(anio=2026, mes=3, documento=doc, saldo=Decimal("200"))
    # Saldo abril: lo rellenan los triggers al registrar el egreso (evita duplicar cxp_uq_saldo_anio_mes_documento).
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=1,
        fecha=date(2026, 4, 15),
        tercero=tercero,
        descripcion="abono",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=UserFactory(),
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=doc,
        valor_pagado=Decimal("300"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )
    return tercero, bodega, cxp


@pytest.mark.django_db
def test_extracto_requiere_permiso():
    user = UserFactory()
    rf = APIRequestFactory()
    req = rf.get(
        "/api/cxp/informe/extracto-cliente/",
        {"anio_inicial": 2026, "mes_inicial": 4, "anio_final": 2026, "mes_final": 4},
    )
    with pytest.raises(CxpError) as exc:
        ExtractoClienteCxpService.consultar(user, req.GET)
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_001"


@pytest.mark.django_db
def test_extracto_rechaza_mes_invalido():
    user = UserFactory()
    _grant_view_documento(user)
    rf = APIRequestFactory()
    req = rf.get(
        "/api/cxp/informe/extracto-cliente/",
        {"anio_inicial": 2026, "mes_inicial": 13, "anio_final": 2026, "mes_final": 4},
    )
    with pytest.raises(CxpError) as exc:
        ExtractoClienteCxpService.consultar(user, req.GET)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_006"


@pytest.mark.django_db
def test_extracto_consulta_ok():
    user = UserFactory()
    _grant_view_documento(user)
    tercero, bodega, _ = _setup_base()
    rf = APIRequestFactory()
    req = rf.get(
        "/api/cxp/informe/extracto-cliente/",
        {
            "anio_inicial": 2026,
            "mes_inicial": 4,
            "anio_final": 2026,
            "mes_final": 4,
            "tercero": tercero.id,
            "bodega": bodega.id,
        },
    )
    out = ExtractoClienteCxpService.consultar(user, req.GET)
    assert out["message"] == "Extracto de proveedores"
    assert len(out["data"]["terceros"]) == 1
    ter = out["data"]["terceros"][0]
    assert ter["abonos"] == Decimal("300")
    assert len(ter["facturas"]) == 1
    movimientos = ter["facturas"][0]["egresos_notas"]
    assert movimientos
    assert movimientos[0]["tipo_movimiento"] == "Comprobante egreso"
