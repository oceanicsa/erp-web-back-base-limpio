"""Reversión contable al eliminar físicamente recibo CxC o egreso CxP."""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXC,
    ORIGEN_CXP,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, DocumentoCtItemFactory
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.cxc.models import ReciboCaja
from ewoa.cxp.models import EgresoPago
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.contabilidad.tests.test_revertir_contabilidad_service import (
    _user_contabilidad,
)
from ewoa.users.tests.factories import UserFactory

PATCH_EMPRESA = (
    "ewoa.contabilidad.services.reversion_interfaz_contabilidad_service."
    "_resolver_empresa_id"
)
PATCH_MODULO = (
    "ewoa.contabilidad.services.reversion_interfaz_contabilidad_service."
    "empresa_tiene_modulo_contabilidad"
)


def _recibo_minimo(user):
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    return ReciboCaja.objects.create(
        bodega=bodega,
        tipo_documento_recibo="recibo",
        numero_recibo=9001,
        fecha=date(2026, 4, 10),
        tercero=tercero,
        descripcion="test",
        usuario=user,
    )


def _egreso_minimo(user):
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    return EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=9002,
        fecha=date(2026, 4, 10),
        tercero=tercero,
        descripcion="test",
        usuario=user,
    )


@pytest.mark.django_db
@patch(PATCH_MODULO, return_value=True)
@patch(PATCH_EMPRESA, return_value=1)
def test_revertir_recibo_cxc_al_eliminar_anula_documento_ct(_emp, _mod):
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_contabilidad()
    recibo = _recibo_minimo(user)
    documento_ct = DocumentoCtFactory(
        recibo_origen=recibo,
        anulado=False,
        anio=2026,
        mes=4,
        dia=10,
        fecha_texto="2026-04-10",
    )
    DocumentoCtItemFactory(documento=documento_ct, debito_credito="D")
    DocumentoCtItemFactory(documento=documento_ct, debito_credito="C")
    ct_id = documento_ct.pk

    resultado = ReversionInterfazContabilidadService.revertir_recibo_cxc_al_eliminar(
        user, recibo.id
    )

    assert resultado["revertido_ct"] is True
    documento_ct = DocumentoCt.objects.get(pk=ct_id)
    assert documento_ct.anulado is True
    assert DocumentoCtAnuladoItem.objects.filter(documento=documento_ct).exists()


@pytest.mark.django_db
@patch(PATCH_MODULO, return_value=True)
@patch(PATCH_EMPRESA, return_value=1)
def test_revertir_egreso_cxp_al_eliminar_descarta_cola_contabilizar(_emp, _mod):
    user = UserFactory()
    egreso = _egreso_minimo(user)
    evento = EventoCola.objects.create(
        dominio=DOMINIO_CONTABILIDAD,
        event_type=EVENT_CONTABILIZAR_DOCUMENTO,
        tenant_id=1,
        correlation_id=f"cxp-comprobante_egreso-{egreso.id}",
        stream="erp_events:contabilidad",
        payload={"origen": ORIGEN_CXP, "documento_id": egreso.id},
        origen=ORIGEN_CXP,
        referencia_id=egreso.id,
        estado=EstadoEventoColaChoices.PUBLICADO,
    )

    resultado = ReversionInterfazContabilidadService.revertir_egreso_cxp_al_eliminar(
        user, egreso.id
    )

    assert resultado["eventos_descartados"] == 1
    assert resultado["revertido_ct"] is False
    evento.refresh_from_db()
    assert evento.estado == EstadoEventoColaChoices.COMPLETADO
    assert evento.ultimo_error == "documento_origen_eliminado"


@pytest.mark.django_db
@patch(PATCH_MODULO, return_value=True)
@patch(PATCH_EMPRESA, return_value=1)
def test_revertir_egreso_cxp_al_eliminar_anula_documento_ct(_emp, _mod):
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    user = _user_contabilidad()
    egreso = _egreso_minimo(user)
    documento_ct = DocumentoCtFactory(
        comp_egreso_origen=egreso,
        anulado=False,
        anio=2026,
        mes=4,
        dia=10,
        fecha_texto="2026-04-10",
    )
    DocumentoCtItemFactory(documento=documento_ct, debito_credito="D")
    DocumentoCtItemFactory(documento=documento_ct, debito_credito="C")
    ct_id = documento_ct.pk

    resultado = ReversionInterfazContabilidadService.revertir_egreso_cxp_al_eliminar(
        user, egreso.id
    )

    assert resultado["revertido_ct"] is True
    documento_ct = DocumentoCt.objects.get(pk=ct_id)
    assert documento_ct.anulado is True


@pytest.mark.django_db
@patch(PATCH_MODULO, return_value=True)
@patch(PATCH_EMPRESA, return_value=1)
def test_revertir_recibo_cxc_descarta_evento_pendiente(_emp, _mod):
    user = UserFactory()
    recibo = _recibo_minimo(user)
    evento = EventoCola.objects.create(
        dominio=DOMINIO_CONTABILIDAD,
        event_type=EVENT_CONTABILIZAR_DOCUMENTO,
        tenant_id=1,
        correlation_id=f"cxc-recibo-{recibo.id}",
        stream="erp_events:contabilidad",
        payload={"origen": ORIGEN_CXC, "documento_id": recibo.id},
        origen=ORIGEN_CXC,
        referencia_id=recibo.id,
        estado=EstadoEventoColaChoices.ERROR,
    )

    resultado = ReversionInterfazContabilidadService.revertir_recibo_cxc_al_eliminar(
        user, recibo.id
    )

    assert resultado["revertido_ct"] is False
    assert resultado["eventos_descartados"] == 1
    evento.refresh_from_db()
    assert evento.ultimo_error == "documento_origen_eliminado"
