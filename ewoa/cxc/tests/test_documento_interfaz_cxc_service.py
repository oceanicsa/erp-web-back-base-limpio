"""
Pruebas de interfaz / revertir documento hacia CxC.
"""

# pylint: disable=duplicate-code,redefined-outer-name

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.errors.errores_documento_interfaz_cxc import (
    DocumentoInterfazCxcConMovimientosError,
    DocumentoInterfazCxcFacturaOrigenRequeridaError,
    DocumentoInterfazCxcFacturaOrigenSinCarteraError,
    DocumentoInterfazCxcFormaPagoInvalidaError,
    DocumentoInterfazCxcModoSinInterfazError,
    DocumentoInterfazCxcNoInterfazadoError,
    DocumentoInterfazCxcOrigenConNotasError,
    DocumentoInterfazCxcPagoPendienteError,
    DocumentoInterfazCxcTipoDocumentoClaseError,
    DocumentoInterfazCxcYaInterfazadoError,
)
from ewoa.cxc.models import ReciboCaja, ReciboFacturaPagada
from ewoa.cxc.models.documento_saldo import DocumentoCxc, SaldoCxc
from ewoa.cxc.services.documento_interfaz_cxc_service import DocumentoInterfazCxcService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazCxcChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazCxcChoices,
)
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    FormaDePagoPlazoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

User = get_user_model()


def _grant_cxc_perms(user):
    for codename in ("add_documentocxc", "delete_documentocxc"):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="cxc",
            content_type__model="documentocxc",
        )
        user.user_permissions.add(perm)


@pytest.fixture
def usuario_cxc(db):
    user = UserFactory()
    _grant_cxc_perms(user)
    return user


@pytest.mark.django_db
class TestDocumentoInterfazCxcService:
    def test_interfazar_crea_documento_cxc_y_saldos(self, usuario_cxc):
        PeriodoFactory(
            anio=2026,
            mes=4,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        PeriodoFactory(
            anio=2026,
            mes=5,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=15, porcentaje_valor=100, porcentaje_iva=0
        )
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=30, porcentaje_valor=0, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("1000.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)

        result = DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)

        assert result["message"] == "Documento registrado en CxC exitosamente"
        assert "saldo" in result["data"]
        doc.refresh_from_db()
        assert doc.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO
        assert DocumentoCxc.objects.filter(documento=doc).count() == 1
        cxc = DocumentoCxc.objects.get(documento=doc)
        assert cxc.fecha_vencimiento == date(2026, 5, 10)
        assert cxc.valor_factura == Decimal("1000.000000")
        assert SaldoCxc.objects.filter(documento=doc).count() == 2

    def test_interfazar_tercero_cxc_usa_operador_crediticio(self, usuario_cxc):
        PeriodoFactory(
            anio=2026,
            mes=4,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=15, porcentaje_valor=100, porcentaje_iva=0
        )
        cliente = TerceroFactory(activo=True, descripcion="Cliente prueba")
        operador = TerceroFactory(activo=True, descripcion="Sistecredito")
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=cliente,
            operador_crediticio=operador,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("500.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)

        result = DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)

        assert result["data"]["tercero"] == operador.id
        assert result["data"]["tercero_desc"] == operador.nombre_persona_o_empresa

    def test_interfazar_pago_mixto_envia_solo_valor_a_credito(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
        forma_efectivo = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma_efectivo,
            plazo=0,
            porcentaje_valor=100,
            porcentaje_iva=0,
        )
        forma_credito = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma_credito,
            plazo=30,
            porcentaje_valor=100,
            porcentaje_iva=0,
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma_credito,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("310000.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("300000.00"),
            valor_cambio=Decimal("0"),
            valor_propina=Decimal("0"),
            usuario=usuario_cxc,
        )
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=forma_credito,
            valor_pago=Decimal("10000.00"),
            valor_cambio=Decimal("0"),
            valor_propina=Decimal("0"),
            usuario=usuario_cxc,
        )

        DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)

        cxc = DocumentoCxc.objects.get(documento=doc)
        assert cxc.forma_de_pago_id == forma_credito.id
        assert cxc.valor_factura == Decimal("10000.000000")
        assert cxc.saldo == Decimal("10000.000000")
        assert list(
            SaldoCxc.objects.filter(documento=doc)
            .order_by("anio", "mes")
            .values_list("saldo", flat=True)
        ) == [Decimal("10000.000000"), Decimal("10000.000000")]

    def test_interfazar_credito_incluye_propina_de_pago(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma_credito = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma_credito,
            plazo=30,
            porcentaje_valor=100,
            porcentaje_iva=0,
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma_credito,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("250200.00"),
            valor_total_bolsas=Decimal("200"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=forma_credito,
            valor_pago=Decimal("250200.00"),
            valor_cambio=Decimal("0"),
            valor_propina=Decimal("10000.00"),
            usuario=usuario_cxc,
        )

        DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)

        cxc = DocumentoCxc.objects.get(documento=doc)
        assert cxc.valor_factura == Decimal("260200.000000")
        assert cxc.saldo == Decimal("260200.000000")

    def test_interfazar_nc_cierra_saldo_cuando_falta_bolsa_en_tot_nc(self, usuario_cxc):
        """
        NC total sin bolsas en cabecera: aplicar saldo CxC restante del origen.
        """
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("250200.00"),
            valor_total_bolsas=Decimal("200"),
            anulado=False,
        )
        item_fv = DocumentoItemFactory(
            documento=fv,
            tot_gran_total=Decimal("250000"),
            cantidad_pendiente=Decimal("0"),
        )
        DocumentoInterfazCxcService().interfazar(usuario_cxc, fv.id)

        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 12),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("250000.00"),
            valor_total_bolsas=Decimal("0"),
            anulado=False,
            factura_origen=fv,
        )
        DocumentoItemFactory(documento=nc, tot_gran_total=Decimal("250000"))
        item_fv.cantidad_pendiente = Decimal("0")
        item_fv.save(update_fields=["cantidad_pendiente"])

        DocumentoInterfazCxcService().interfazar(usuario_cxc, nc.id)

        fv_cxc = DocumentoCxc.objects.get(documento=fv)
        assert fv_cxc.saldo == Decimal("0.000000")
        assert fv_cxc.valor_notas_credito == Decimal("250200.000000")

    def test_interfazar_rechaza_clase_no_permitida(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
        )
        DocumentoItemFactory(documento=doc)

        with pytest.raises(DocumentoInterfazCxcTipoDocumentoClaseError) as exc:
            DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)
        assert exc.value.detail["errors"][0]["code"] == "TIPDINV_006"

    def test_revertir_elimina_cxc_y_saldos(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("500.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)
        DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)
        assert DocumentoCxc.objects.filter(documento=doc).exists()

        out = DocumentoInterfazCxcService().revertir_interfaz(usuario_cxc, doc.id)
        assert out["message"] == "Documento revertido de CxC exitosamente"
        doc.refresh_from_db()
        assert doc.estado_interfaz_cxc == EstadoInterfazCxcChoices.SIN_INTERFAZAR
        assert not DocumentoCxc.objects.filter(documento=doc).exists()
        assert not SaldoCxc.objects.filter(documento=doc).exists()

    def test_interfazar_rechaza_pago_multiple_sin_pagar(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("100.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)

        with pytest.raises(DocumentoInterfazCxcPagoPendienteError) as exc:
            DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)
        assert exc.value.detail["errors"][0]["code"] == "CXCINT_002"

    def test_interfazar_rechaza_ya_interfazado(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.INTERFAZADO,
            tot_gran_total=Decimal("50.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)

        with pytest.raises(DocumentoInterfazCxcYaInterfazadoError) as exc:
            DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)
        assert exc.value.detail["errors"][0]["code"] == "CXCINT_003"

    def test_interfazar_rechaza_modo_tipo_sin_interfaz_cxc(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.SIN_INTERFAZ,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("80.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)

        with pytest.raises(DocumentoInterfazCxcModoSinInterfazError) as exc:
            DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)
        assert exc.value.detail["errors"][0]["code"] == "TIPDINV_020"

    def test_revertir_rechaza_documento_sin_interfazar(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("10.00"),
            anulado=False,
        )

        with pytest.raises(DocumentoInterfazCxcNoInterfazadoError) as exc:
            DocumentoInterfazCxcService().revertir_interfaz(usuario_cxc, doc.id)
        assert exc.value.detail["errors"][0]["code"] == "CXCINT_020"

    def test_revertir_rechaza_documento_con_movimientos_cxc(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.INTERFAZADO,
            tot_gran_total=Decimal("500.00"),
            anulado=False,
        )
        item = DocumentoItemFactory(documento=doc)
        DocumentoCxc.objects.create(
            documento=doc,
            forma_de_pago=forma,
            fecha_vencimiento=date(2026, 4, 10),
            valor_factura=Decimal("500.00"),
            saldo=Decimal("500.00"),
        )
        SaldoCxc.objects.update_or_create(
            anio=2026,
            mes=4,
            documento=doc,
            defaults={"saldo": Decimal("500.00")},
        )
        recibo = ReciboCaja.objects.create(
            bodega=item.bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=1,
            fecha=date(2026, 4, 10),
            tercero=doc.tercero,
            descripcion="Aplicacion para bloqueo revertir",
            usuario=usuario_cxc,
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

        with pytest.raises(DocumentoInterfazCxcConMovimientosError) as exc:
            DocumentoInterfazCxcService().revertir_interfaz(usuario_cxc, doc.id)
        assert exc.value.detail["errors"][0]["code"] == "CXCINT_022"

    def test_interfazar_pago_multiple_toma_forma_con_mayor_plazo(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)

        forma_corta = FormaDePagoFactory(activo=True)
        forma_larga = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma_corta,
            plazo=10,
            porcentaje_valor=100,
            porcentaje_iva=0,
        )
        FormaDePagoPlazoFactory(
            forma_de_pago=forma_larga,
            plazo=35,
            porcentaje_valor=100,
            porcentaje_iva=0,
        )

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=None,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("450.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=forma_corta,
            valor_pago=Decimal("150"),
            usuario=usuario_cxc,
        )
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=forma_larga,
            valor_pago=Decimal("300"),
            usuario=usuario_cxc,
        )

        out = DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)

        cxc = DocumentoCxc.objects.get(documento=doc)
        assert cxc.forma_de_pago_id == forma_larga.id
        assert cxc.fecha_vencimiento == date(2026, 5, 15)
        assert out["data"]["forma_de_pago"] == forma_larga.id

    def test_interfazar_pago_multiple_sin_pagos_rechaza_forma_de_pago(
        self, usuario_cxc
    ):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=None,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("200.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)

        with pytest.raises(DocumentoInterfazCxcFormaPagoInvalidaError):
            DocumentoInterfazCxcService().interfazar(usuario_cxc, doc.id)

    def test_interfazar_nc_aplica_a_factura_origen_y_no_deja_saldo_propio(
        self, usuario_cxc
    ):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("1165000.00"),
            anulado=False,
            prefijo="01",
            numero_documento=5,
        )
        DocumentoItemFactory(documento=fv)
        DocumentoInterfazCxcService().interfazar(usuario_cxc, fv.id)

        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 12),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("1165000.00"),
            anulado=False,
            prefijo="01",
            numero_documento=2,
            factura_origen=fv,
        )
        DocumentoItemFactory(documento=nc)
        DocumentoInterfazCxcService().interfazar(usuario_cxc, nc.id)

        fv_cxc = DocumentoCxc.objects.get(documento=fv)
        nc_cxc = DocumentoCxc.objects.get(documento=nc)
        assert fv_cxc.saldo == Decimal("0.000000")
        assert fv_cxc.valor_notas_credito == Decimal("1165000.000000")
        assert nc_cxc.saldo == Decimal("0.000000")

        with pytest.raises(DocumentoInterfazCxcOrigenConNotasError):
            DocumentoInterfazCxcService().revertir_interfaz(usuario_cxc, fv.id)

        DocumentoInterfazCxcService().revertir_interfaz(usuario_cxc, nc.id)
        fv_cxc.refresh_from_db()
        assert fv_cxc.saldo == Decimal("1165000.000000")
        assert fv_cxc.valor_notas_credito == Decimal("0.000000")

    def test_nc_tipo_sin_interfaz_aplica_saldo_en_factura_origen_en_cartera(
        self, usuario_cxc
    ):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.SIN_INTERFAZ,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("85000.00"),
            anulado=False,
            prefijo="01",
            numero_documento=1794,
        )
        DocumentoItemFactory(documento=fv)
        DocumentoInterfazCxcService().interfazar(usuario_cxc, fv.id)

        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 12),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("85000.00"),
            anulado=False,
            prefijo="01",
            numero_documento=1,
            factura_origen=fv,
        )
        DocumentoItemFactory(documento=nc)

        out = (
            DocumentoInterfazCxcService().aplicar_nota_en_cartera_desde_factura_origen(
                usuario_cxc, nc.id
            )
        )
        assert out["aplica"] is True

        fv_cxc = DocumentoCxc.objects.get(documento=fv)
        assert fv_cxc.saldo == Decimal("0.000000")
        assert fv_cxc.valor_notas_credito == Decimal("85000.000000")
        assert not DocumentoCxc.objects.filter(documento=nc).exists()
        nc.refresh_from_db()
        assert nc.estado_interfaz_cxc == EstadoInterfazCxcChoices.INTERFAZADO

    def test_interfazar_nd_aumenta_saldo_factura_origen(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_nd = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("1000.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=fv)
        DocumentoInterfazCxcService().interfazar(usuario_cxc, fv.id)

        nd = DocumentoFactory(
            tipo_de_documento=tipo_nd,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 11),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("250.00"),
            anulado=False,
            factura_origen=fv,
        )
        DocumentoItemFactory(documento=nd)
        DocumentoInterfazCxcService().interfazar(usuario_cxc, nd.id)

        fv_cxc = DocumentoCxc.objects.get(documento=fv)
        assert fv_cxc.saldo == Decimal("1250.000000")
        assert fv_cxc.valor_notas_debito == Decimal("250.000000")
        assert DocumentoCxc.objects.get(documento=nd).saldo == Decimal("0.000000")

    def test_interfazar_nc_sin_origen_error(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("100.00"),
            anulado=False,
            factura_origen=None,
        )
        DocumentoItemFactory(documento=nc)
        with pytest.raises(DocumentoInterfazCxcFacturaOrigenRequeridaError):
            DocumentoInterfazCxcService().interfazar(usuario_cxc, nc.id)

    def test_interfazar_nc_origen_sin_cartera_error(self, usuario_cxc):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("100.00"),
            anulado=False,
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 11),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("100.00"),
            anulado=False,
            factura_origen=fv,
        )
        DocumentoItemFactory(documento=nc)
        with pytest.raises(DocumentoInterfazCxcFacturaOrigenSinCarteraError):
            DocumentoInterfazCxcService().interfazar(usuario_cxc, nc.id)
