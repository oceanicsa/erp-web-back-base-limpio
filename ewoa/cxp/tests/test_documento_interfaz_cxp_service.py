"""
Pruebas de interfaz / revertir documento hacia CxP.
"""

# pylint: disable=redefined-outer-name

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxp.models.documento_saldo import DocumentoCxp, SaldoCxp
from ewoa.cxp.services.documento_interfaz_cxp_service import DocumentoInterfazCxpService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazCxpChoices,
    EstadoPagoChoices,
    ModoDetalleDocumentoChoices,
)
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazCxpChoices,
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


def _grant_cxp_perms(user):
    for codename in ("add_documentocxp", "delete_documentocxp"):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="cxp",
            content_type__model="documentocxp",
        )
        user.user_permissions.add(perm)


@pytest.fixture
def usuario_cxp(db):
    user = UserFactory()
    _grant_cxp_perms(user)
    return user


@pytest.mark.django_db
class TestDocumentoInterfazCxpService:
    def test_interfazar_crea_documento_cxp_y_saldos(self, usuario_cxp):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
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
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("1000.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)

        out = DocumentoInterfazCxpService().interfazar(usuario_cxp, doc.id)

        assert out["message"] == "Documento registrado en CxP exitosamente"
        doc.refresh_from_db()
        assert doc.estado_interfaz_cxp == EstadoInterfazCxpChoices.INTERFAZADO
        assert DocumentoCxp.objects.filter(documento=doc).count() == 1
        cxp = DocumentoCxp.objects.get(documento=doc)
        assert cxp.saldo == Decimal("1000.000000")
        assert SaldoCxp.objects.filter(documento=doc).count() == 2

    def test_interfazar_pago_mixto_envia_solo_valor_a_credito(self, usuario_cxp):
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
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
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
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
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
            usuario=usuario_cxp,
        )
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=forma_credito,
            valor_pago=Decimal("10000.00"),
            valor_cambio=Decimal("0"),
            valor_propina=Decimal("0"),
            usuario=usuario_cxp,
        )

        DocumentoInterfazCxpService().interfazar(usuario_cxp, doc.id)

        cxp = DocumentoCxp.objects.get(documento=doc)
        assert cxp.forma_de_pago_id == forma_credito.id
        assert cxp.valor_obligacion == Decimal("10000.000000")
        assert cxp.saldo == Decimal("10000.000000")
        assert list(
            SaldoCxp.objects.filter(documento=doc)
            .order_by("anio", "mes")
            .values_list("saldo", flat=True)
        ) == [Decimal("10000.000000"), Decimal("10000.000000")]

    def test_interfazar_credito_sin_plazos_usa_fallback_dian(self, usuario_cxp):
        """
        Forma Crédito DIAN sin filas en ttp_forma_pago_plazo debe interfazar.
        """
        from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian

        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(
            activo=True,
            descripcion="Crédito",
            metodo_pago_dian=ValoresMetodoDePagoDian.CREDITO,
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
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
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("23800.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)
        DocumentoPagoFactory(
            documento=doc,
            forma_pago=forma,
            valor_pago=Decimal("23800.00"),
            valor_cambio=Decimal("0"),
            valor_propina=Decimal("0"),
            usuario=usuario_cxp,
        )

        DocumentoInterfazCxpService().interfazar(usuario_cxp, doc.id)

        cxp = DocumentoCxp.objects.get(documento=doc)
        assert cxp.forma_de_pago_id == forma.id
        assert cxp.valor_obligacion == Decimal("23800.000000")
        assert cxp.fecha_vencimiento == date(2026, 5, 10)

    def test_revertir_elimina_cxp_y_saldos(self, usuario_cxp):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=TerceroFactory(activo=True),
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("500.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=doc)
        DocumentoInterfazCxpService().interfazar(usuario_cxp, doc.id)
        assert DocumentoCxp.objects.filter(documento=doc).exists()

        out = DocumentoInterfazCxpService().revertir_interfaz(usuario_cxp, doc.id)
        assert out["message"] == "Documento revertido de CxP exitosamente"
        doc.refresh_from_db()
        assert doc.estado_interfaz_cxp == EstadoInterfazCxpChoices.SIN_INTERFAZAR
        assert not DocumentoCxp.objects.filter(documento=doc).exists()
        assert not SaldoCxp.objects.filter(documento=doc).exists()

    def test_interfazar_nc_aplica_a_factura_origen(self, usuario_cxp):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo_fc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        fc = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("800.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=fc)
        DocumentoInterfazCxpService().interfazar(usuario_cxp, fc.id)

        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 12),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("800.00"),
            anulado=False,
            factura_origen=fc,
        )
        DocumentoItemFactory(documento=nc)
        DocumentoInterfazCxpService().interfazar(usuario_cxp, nc.id)

        fc_cxp = DocumentoCxp.objects.get(documento=fc)
        assert fc_cxp.saldo == Decimal("0.000000")
        assert fc_cxp.valor_notas_credito == Decimal("800.000000")
        assert DocumentoCxp.objects.get(documento=nc).saldo == Decimal("0.000000")

    def test_interfazar_nd_aumenta_obligacion_origen(self, usuario_cxp):
        PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo_fc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_nd = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        fc = DocumentoFactory(
            tipo_de_documento=tipo_fc,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 10),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("500.00"),
            anulado=False,
        )
        DocumentoItemFactory(documento=fc)
        DocumentoInterfazCxpService().interfazar(usuario_cxp, fc.id)

        nd = DocumentoFactory(
            tipo_de_documento=tipo_nd,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 4, 11),
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("80.00"),
            anulado=False,
            factura_origen=fc,
        )
        DocumentoItemFactory(documento=nd)
        DocumentoInterfazCxpService().interfazar(usuario_cxp, nd.id)

        fc_cxp = DocumentoCxp.objects.get(documento=fc)
        assert fc_cxp.saldo == Decimal("580.000000")
        assert fc_cxp.valor_notas_debito == Decimal("80.000000")

    def test_interfazar_fc_modo_gasto_sin_items_inventario(self, usuario_cxp):
        PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=30, porcentaje_valor=100, porcentaje_iva=0
        )
        ter = TerceroFactory(activo=True)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_cxp=ModoInterfazCxpChoices.INTERFAZ_CXP,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=ter,
            forma_de_pago=forma,
            fecha=date(2026, 11, 10),
            modo_detalle=ModoDetalleDocumentoChoices.GASTO,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_interfaz_cxp=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
            tot_gran_total=Decimal("70.00"),
            anulado=False,
        )
        cat, _ = CategoriaGasto.objects.get_or_create(
            codigo="ADM-CXP-G",
            defaults={"nombre": "Admin CxP gasto", "activo": True},
        )
        gasto = Gasto.objects.create(
            codigo="G-CXP-01",
            nombre="Acueducto test",
            categoria=cat,
            activo=True,
        )
        GastoDocumento.objects.create(
            documento=doc,
            gasto=gasto,
            valor_base=Decimal("50"),
            valor_iva=Decimal("0"),
            valor_consumo=Decimal("5"),
            valor_icui=Decimal("5"),
            valor_ibua=Decimal("10"),
            valor_total=Decimal("70"),
        )

        out = DocumentoInterfazCxpService().interfazar(usuario_cxp, doc.id)

        assert out["message"] == "Documento registrado en CxP exitosamente"
        assert DocumentoCxp.objects.filter(documento=doc).count() == 1
