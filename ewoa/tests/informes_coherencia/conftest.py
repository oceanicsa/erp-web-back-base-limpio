"""Fixtures compartidas para escenarios de coherencia."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices, EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.parametros_venta_forma_pago import (
    MODO_DOCUMENTO,
    MODO_FORMA_PAGO_RESUMIDO,
    VentaFormaPagoParametros,
)
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory
from ewoa.users.tests.factories import UserFactory


def request_con_formato(formato: str):
    return type("Req", (), {"user": None, "GET": {"formato": formato}})()


@pytest.fixture
def usuario_lectura_documentos():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="view_documento",
        content_type__app_label="inventory",
        content_type__model="documento",
    )
    user.user_permissions.add(perm)
    user.is_superuser = True
    user.save()
    return user


@pytest.fixture
def escenario_pos_dia_cerrado():
    """
    Un FV cerrado en bodega POS con totales alineados ítem ↔ cabecera.
    """
    fecha_d = date(2026, 7, 15)
    bodega = BodegaFactory(prefijo="01")
    PeriodoFactory(anio=2026, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
    PosControlDiario.objects.create(
        fecha=fecha_d,
        bodega=bodega,
        esta_aperturado=False,
        base_inicial=Decimal("0"),
    )
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        codigo="FVCOH",
    )
    mesa = PosSeccionMesaFactory(seccion_bodega=PosSeccionBodegaFactory(bodega=bodega))
    monto = Decimal("119000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        prefijo=bodega.prefijo,
        numero_documento=501,
        fecha=fecha_d,
        fecha_cierre=fecha_d,
        mesa=mesa,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.PAGADO,
        anulado=False,
        tot_gran_total=monto,
        tot_valor_iva=Decimal("19000"),
    )
    DocumentoItemFactory(
        documento=doc,
        bodega=bodega,
        cantidad=Decimal("2"),
        precio_unitario=Decimal("50000"),
        tot_base=Decimal("100000"),
        tot_valor_iva=Decimal("19000"),
        tot_gran_total=monto,
    )
    efectivo = FormaDePagoFactory(descripcion="Efectivo coh")
    DocumentoPagoFactory(
        documento=doc,
        forma_pago=efectivo,
        valor_pago=monto,
    )
    user = UserFactory(bodega=bodega)
    perm_pos = Permission.objects.get(
        codename="view_poscontroldiario",
        content_type__app_label="pos",
    )
    perm_doc = Permission.objects.get(
        codename="view_documento",
        content_type__app_label="inventory",
        content_type__model="documento",
    )
    user.user_permissions.add(perm_pos, perm_doc)
    user.is_superuser = True
    user.save()
    return {
        "fecha": fecha_d,
        "bodega": bodega,
        "user": user,
        "tipo_fv": tipo_fv,
        "doc": doc,
        "monto_neto": monto,
    }


def parametros_informe_forma_pago(
    fecha_d: date,
    bodega_id: int,
    *,
    modo: str = MODO_DOCUMENTO,
    tipos_doc=None,
    incluir_nc: bool = False,
) -> VentaFormaPagoParametros:
    return VentaFormaPagoParametros(
        fecha_inicial=fecha_d,
        fecha_final=fecha_d,
        bodega_ids=(bodega_id,),
        modo=modo,
        incluir_nc=incluir_nc,
        incluir_recibos_pos=False,
        formas_pago=frozenset(),
        tercero_id=None,
        aplica_filtro_hora=False,
        hora_inicial_aplicada=None,
        hora_final_aplicada=None,
        tipos_doc=tipos_doc,
    )


@pytest.fixture
def escenario_pos_fv_y_nc():
    """FV + NC mismo día operativo; ventas netas = FV − NC."""
    fecha_d = date(2026, 8, 2)
    bodega = BodegaFactory(prefijo="02")
    PeriodoFactory(anio=2026, mes=8, estado=EstadoPeriodoChoices.ABIERTO)
    PosControlDiario.objects.create(
        fecha=fecha_d,
        bodega=bodega,
        esta_aperturado=False,
        base_inicial=Decimal("0"),
    )
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        codigo="FVNC",
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        codigo="NCNC",
    )
    mesa = PosSeccionMesaFactory(seccion_bodega=PosSeccionBodegaFactory(bodega=bodega))
    monto_fv = Decimal("50000")
    monto_nc = Decimal("9000")
    doc_fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        prefijo=bodega.prefijo,
        numero_documento=10,
        fecha=fecha_d,
        fecha_cierre=fecha_d,
        mesa=mesa,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.PAGADO,
        anulado=False,
        tot_gran_total=monto_fv,
    )
    DocumentoItemFactory(
        documento=doc_fv,
        bodega=bodega,
        tot_gran_total=monto_fv,
    )
    doc_nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        prefijo=bodega.prefijo,
        numero_documento=11,
        fecha=fecha_d,
        fecha_cierre=fecha_d,
        factura_origen=doc_fv,
        mesa=mesa,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_pago=EstadoPagoChoices.PAGADO,
        anulado=False,
        tot_gran_total=monto_nc,
    )
    DocumentoItemFactory(
        documento=doc_nc,
        bodega=bodega,
        tot_gran_total=monto_nc,
    )
    fp = FormaDePagoFactory(descripcion="Efectivo NC")
    DocumentoPagoFactory(documento=doc_fv, forma_pago=fp, valor_pago=monto_fv)
    DocumentoPagoFactory(documento=doc_nc, forma_pago=fp, valor_pago=monto_nc)

    user = UserFactory(bodega=bodega)
    for codename in ("view_poscontroldiario",):
        user.user_permissions.add(
            Permission.objects.get(
                codename=codename,
                content_type__app_label="pos",
            )
        )
    user.user_permissions.add(
        Permission.objects.get(
            codename="view_documento",
            content_type__app_label="inventory",
            content_type__model="documento",
        )
    )
    user.is_superuser = True
    user.save()

    return {
        "fecha": fecha_d,
        "bodega": bodega,
        "user": user,
        "tipo_fv": tipo_fv,
        "tipo_nc": tipo_nc,
        "monto_neto": monto_fv - monto_nc,
        "monto_fv": monto_fv,
        "monto_nc": monto_nc,
    }
