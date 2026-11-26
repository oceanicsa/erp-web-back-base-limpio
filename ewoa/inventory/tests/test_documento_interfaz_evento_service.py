from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.models import ReciboCaja, ReciboFacturaPagada
from ewoa.cxc.models.documento_saldo import DocumentoCxc
from ewoa.cxp.models.documento_saldo import DocumentoCxp
from ewoa.cxp.models.egreso_pago import EgresoObligacionPagada, EgresoPago
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import (
    DocumentoDeleteError,
    DocumentoInvalidDataError,
)
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazCxcChoices,
    EstadoInterfazCxpChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazCxcChoices,
    ModoInterfazCxpChoices,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    FormaDePagoPlazoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant(user, app_label: str, model: str, codename: str) -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label=app_label,
        content_type__model=model,
    )
    user.user_permissions.add(perm)


def _user_all_perms() -> object:
    user = UserFactory()
    _grant(user, "inventory", "documento", "change_documento")
    _grant(user, "inventory", "documentopago", "add_documentopago")
    _grant(user, "inventory", "documentopago", "delete_documentopago")
    _grant(user, "cxc", "documentocxc", "add_documentocxc")
    _grant(user, "cxc", "documentocxc", "delete_documentocxc")
    _grant(user, "cxp", "documentocxp", "add_documentocxp")
    _grant(user, "cxp", "documentocxp", "delete_documentocxp")
    return user


def _add_item(documento) -> None:
    DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        bodega=BodegaFactory(activo=True),
        producto=ProductoFactory(activo=True),
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=TerceroFactory(activo=True),
        cantidad=1,
        costo_unitario=1000.0,
        precio_unitario=1000.0,
    )


@pytest.mark.django_db
def test_pagar_multiple_plazo_mayor_cero_interfaza_cxc():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    forma = FormaDePagoFactory(activo=True)
    FormaDePagoPlazoFactory(
        forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
        modo_interfaz_cxp=ModoInterfazCxpChoices.SIN_INTERFAZ,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2026, 5, 10),
        tercero=TerceroFactory(activo=True),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        tot_gran_total=Decimal("1000"),
        anulado=False,
    )
    _add_item(doc)
    DocumentoService.pagar_documento(
        user,
        doc.id,
        {"pagos": [{"forma_pago": forma.id, "valor_pago": "1000"}]},
    )
    doc.refresh_from_db()
    assert doc.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA
    assert doc.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO


@pytest.mark.django_db
def test_pagar_multiple_plazo_cero_no_interfaza_cxc():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    forma = FormaDePagoFactory(activo=True)
    FormaDePagoPlazoFactory(
        forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2026, 5, 10),
        tercero=TerceroFactory(activo=True),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        tot_gran_total=Decimal("1000"),
        anulado=False,
    )
    _add_item(doc)
    DocumentoService.pagar_documento(
        user,
        doc.id,
        {"pagos": [{"forma_pago": forma.id, "valor_pago": "1000"}]},
    )
    doc.refresh_from_db()
    assert doc.estado_interfaz_cxc == EstadoInterfazCxcChoices.SIN_INTERFAZAR


@pytest.mark.django_db
def test_cerrar_edicion_unico_plazo_mayor_cero_interfaza_cxp():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    forma = FormaDePagoFactory(activo=True)
    FormaDePagoPlazoFactory(
        forma_de_pago=forma, plazo=15, porcentaje_valor=100, porcentaje_iva=0
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        modo_interfaz_cxc=ModoInterfazCxcChoices.SIN_INTERFAZ,
        modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        forma_de_pago=forma,
        fecha=date(2026, 5, 10),
        tercero=TerceroFactory(activo=True),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        tot_gran_total=Decimal("800"),
        anulado=False,
    )
    _add_item(doc)
    out = DocumentoService.cerrar_edicion(user, doc.id)
    doc.refresh_from_db()
    assert out["data"]["estado_edicion"] == int(EstadoEdicionChoices.EDICION_CERRADA)
    assert doc.estado_interfaz_cxp == EstadoInterfazCxpChoices.INTERFAZADO


@pytest.mark.django_db
def test_cerrar_edicion_ya_cerrado_error_docinv_008():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    doc = DocumentoFactory(
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        fecha=date(2026, 5, 10),
        tot_gran_total=Decimal("100"),
        anulado=False,
        tipo_de_documento=TipoDocumentoFactory(activo=True),
    )
    _add_item(doc)
    with pytest.raises(DocumentoDeleteError) as exc:
        DocumentoService.cerrar_edicion(user, doc.id)
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_008"


@pytest.mark.django_db
def test_abrir_edicion_ya_abierto_error_docinv_008():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    doc = DocumentoFactory(
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        fecha=date(2026, 5, 10),
        tot_gran_total=Decimal("100"),
        anulado=False,
        tipo_de_documento=TipoDocumentoFactory(activo=True),
    )
    with pytest.raises(DocumentoDeleteError) as exc:
        DocumentoService.abrir_edicion(user, doc.id)
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_008"


@pytest.mark.django_db
def test_revertir_pago_interfazado_sin_movimientos_abre_y_desinterfaza():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    forma = FormaDePagoFactory(activo=True)
    FormaDePagoPlazoFactory(
        forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        forma_de_pago=forma,
        fecha=date(2026, 5, 10),
        tercero=TerceroFactory(activo=True),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        tot_gran_total=Decimal("500"),
        anulado=False,
    )
    _add_item(doc)
    DocumentoService.pagar_documento(
        user,
        doc.id,
        {"pagos": [{"forma_pago": forma.id, "valor_pago": "500"}]},
    )
    DocumentoService.revertir_pago(user, doc.id)
    doc.refresh_from_db()
    assert doc.estado_pago == EstadoPagoChoices.SIN_PAGAR
    assert doc.estado_edicion == EstadoEdicionChoices.EN_EDICION
    assert doc.estado_interfaz_cxc == EstadoInterfazCxcChoices.SIN_INTERFAZAR


@pytest.mark.django_db
def test_abrir_edicion_con_abonos_cxc_lanza_docinv_030():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    ter = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True)
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        forma_de_pago=forma,
        fecha=date(2026, 5, 10),
        tercero=ter,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_interfaz_cxc=EstadoInterfazCxcChoices.INTERFAZADO,
        tot_gran_total=Decimal("500"),
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 10),
        valor_factura=Decimal("500"),
        saldo=Decimal("500"),
    )
    recibo = ReciboCaja.objects.create(
        bodega=BodegaFactory(activo=True),
        tipo_documento_recibo="recibo",
        numero_recibo=1,
        fecha=date(2026, 5, 10),
        tercero=ter,
        descripcion="abono",
        usuario=user,
    )
    ReciboFacturaPagada.objects.create(
        recibo_caja=recibo,
        documento=doc,
        valor_pagado=Decimal("50"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )

    with pytest.raises(DocumentoInvalidDataError) as exc:
        DocumentoService.abrir_edicion(user, doc.id)
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_030"


@pytest.mark.django_db
def test_abrir_edicion_con_pagos_cxp_lanza_docinv_040():
    user = _user_all_perms()
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    ter = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True)
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
        activo=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        forma_de_pago=forma,
        fecha=date(2026, 5, 10),
        tercero=ter,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_interfaz_cxp=EstadoInterfazCxpChoices.INTERFAZADO,
        tot_gran_total=Decimal("700"),
        anulado=False,
    )
    DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 10),
        valor_obligacion=Decimal("700"),
        saldo=Decimal("700"),
    )
    eg = EgresoPago.objects.create(
        bodega=BodegaFactory(activo=True),
        tipo_documento_egreso=1,
        numero_egreso=1,
        fecha=date(2026, 5, 10),
        tercero=ter,
        descripcion="pago",
        anulado=False,
        valor_anticipo_aplicado=Decimal("0"),
        valor_excedente=Decimal("0"),
        excedente_es_anticipo=False,
        usuario=user,
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=eg,
        documento=doc,
        valor_pagado=Decimal("100"),
        valor_descuento=Decimal("0"),
        valor_retefuente=Decimal("0"),
        valor_reteica=Decimal("0"),
        ajuste_al_peso=Decimal("0"),
    )

    with pytest.raises(DocumentoInvalidDataError) as exc:
        DocumentoService.abrir_edicion(user, doc.id)
    assert exc.value.detail["errors"][0]["code"] == "DOCINV_040"
