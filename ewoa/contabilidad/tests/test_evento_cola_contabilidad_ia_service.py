"""EventoColaContabilidadIaService — CxC/CxP y parametrización."""

from datetime import date

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXC,
    ORIGEN_CXP,
    ORIGEN_POS,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.services.evento_cola_contabilidad_ia_service import (
    EventoColaContabilidadIaService,
)
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, TipoComprobanteFactory
from ewoa.core.models.evento_cola import EventoCola, EstadoEventoColaChoices
from ewoa.cxc.models.recibo import (
    EstadoInterfazContabilidadChoices,
    ReciboCaja,
    TipoDocumentoReciboChoices,
)
from ewoa.cxp.models.egreso_pago import EgresoPago, TipoDocumentoEgresoChoices
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.tests.factories import PosReciboIngresoFactory
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _evento(
    origen: str,
    referencia_id: int,
    *,
    payload: dict | None = None,
) -> EventoCola:
    return EventoCola.objects.create(
        dominio="contabilidad",
        event_type=EVENT_CONTABILIZAR_DOCUMENTO,
        tenant_id=1,
        correlation_id=f"test-{origen}-{referencia_id}",
        stream="test:contabilidad",
        origen=origen,
        referencia_id=referencia_id,
        payload=payload or {},
        estado=EstadoEventoColaChoices.COMPLETADO,
    )


@pytest.fixture
def metodo_parametrizacion():
    reg = ContabilidadMetodoIa.obtener_o_crear()
    reg.metodo = "parametrizacion"
    reg.save(update_fields=["metodo", "updated_at"])
    return reg


def test_resolver_cxc_contabilizado_con_documento_ct(metodo_parametrizacion):
    bodega = BodegaFactory()
    tercero = TerceroFactory()
    user = UserFactory()
    recibo = ReciboCaja.objects.create(
        bodega=bodega,
        tipo_documento_recibo=TipoDocumentoReciboChoices.RECIBO,
        numero_recibo=9001,
        fecha=date(2026, 10, 26),
        tercero=tercero,
        usuario=user,
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.INTERFAZADO,
    )
    tipo = TipoComprobanteFactory(cxc_recibo_de_caja=True)
    ct = DocumentoCtFactory(
        tipo_comprobante=tipo,
        recibo_origen=recibo,
        usuario=user,
    )
    ev = _evento(ORIGEN_CXC, recibo.pk)

    resultado = EventoColaContabilidadIaService.resolver_mapa([ev])[ev.pk]

    assert resultado["codigo"] == "contabilizado_parametrizacion"
    assert resultado["detalle"]["documento_ct_id"] == ct.pk
    assert "CT #" in resultado["resumen"]


def test_resolver_cxp_contabilizado_con_documento_ct(metodo_parametrizacion):
    bodega = BodegaFactory()
    tercero = TerceroFactory()
    user = UserFactory()
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=TipoDocumentoEgresoChoices.PAGO_EGRESO,
        numero_egreso=9002,
        fecha=date(2026, 10, 26),
        tercero=tercero,
        usuario=user,
        descripcion="test",
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.INTERFAZADO,
    )
    tipo = TipoComprobanteFactory(cxp_comprobante_de_egreso=True)
    ct = DocumentoCtFactory(
        tipo_comprobante=tipo,
        comp_egreso_origen=egreso,
        usuario=user,
    )
    ev = _evento(ORIGEN_CXP, egreso.pk)

    resultado = EventoColaContabilidadIaService.resolver_mapa([ev])[ev.pk]

    assert resultado["codigo"] == "contabilizado_parametrizacion"
    assert resultado["detalle"]["documento_ct_id"] == ct.pk


def test_resolver_pos_ingreso_contabilizado_con_documento_ct(metodo_parametrizacion):
    user = UserFactory()
    recibo_pos = PosReciboIngresoFactory(
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.INTERFAZADO,
    )
    tipo = TipoComprobanteFactory(pos_recibo_ingreso=True)
    ct = DocumentoCtFactory(
        tipo_comprobante=tipo,
        pos_recibo_ingreso_origen=recibo_pos,
        usuario=user,
    )
    ev = _evento(
        ORIGEN_POS,
        recibo_pos.pk,
        payload={"tipo_recibo_pos": TIPO_RECIBO_POS_INGRESO},
    )

    resultado = EventoColaContabilidadIaService.resolver_mapa([ev])[ev.pk]

    assert resultado["codigo"] == "contabilizado_parametrizacion"
    assert resultado["detalle"]["documento_ct_id"] == ct.pk
