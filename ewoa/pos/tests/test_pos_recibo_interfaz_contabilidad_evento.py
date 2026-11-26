"""Pruebas HU-CTB-002 F6 — publicador contabilidad desde POS."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_POS,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.inventory.tests.factories import BodegaFactory, FormaDePagoFactory
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices,
    PosReciboIngreso,
)
from ewoa.pos.services.pos_recibo_interfaz_contabilidad_service import (
    PosReciboInterfazContabilidadService,
)
from ewoa.users.tests.factories import UserFactory

PATCH_MODULO = (
    "ewoa.pos.services.pos_recibo_interfaz_contabilidad_service."
    "empresa_tiene_modulo_contabilidad"
)
PATCH_EMPRESA = (
    "ewoa.pos.services.pos_recibo_interfaz_contabilidad_service." "_resolver_empresa_id"
)
PATCH_PUBLISH = "ewoa.core.queue.outbox.EventPublisher.publish"


@pytest.fixture
def on_commit_flush():
    callbacks: list = []

    def _capture(func):
        callbacks.append(func)

    def _flush():
        pending = list(callbacks)
        callbacks.clear()
        for callback in pending:
            callback()

    with patch("django.db.transaction.on_commit", side_effect=_capture):
        yield _flush


@pytest.fixture
def empresa_contabilidad():
    with (
        patch(PATCH_EMPRESA, return_value=7),
        patch(PATCH_MODULO, return_value=True),
    ):
        yield


def _recibo_ingreso() -> PosReciboIngreso:
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    forma = FormaDePagoFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    return PosReciboIngreso.objects.create(
        bodega=bodega,
        numero=1,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        forma_de_pago=forma,
        valor=Decimal("1000"),
        anulado=False,
        usuario=user,
    )


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestPosReciboInterfazContabilidadService:
    def test_encola_recibo_ingreso_marca_en_proceso(
        self, empresa_contabilidad, on_commit_flush
    ):
        TipoComprobanteFactory(activo=True, pos_recibo_ingreso=True)
        recibo = _recibo_ingreso()

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = PosReciboInterfazContabilidadService.encolar_si_aplica(
                None, recibo
            )
            on_commit_flush()

        assert result["encolado"] is True
        assert result["tipo_recibo_pos"] == TIPO_RECIBO_POS_INGRESO
        recibo.refresh_from_db()
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        mock_publish.assert_called_once()
        evento = EventoCola.objects.get()
        assert evento.dominio == DOMINIO_CONTABILIDAD
        assert evento.origen == ORIGEN_POS
        assert evento.event_type == EVENT_CONTABILIZAR_DOCUMENTO
        assert evento.payload["documento_id"] == recibo.pk
        assert evento.estado == EstadoEventoColaChoices.PUBLICADO

    def test_sin_modulo_no_encola(self, on_commit_flush):
        recibo = _recibo_ingreso()
        with patch(PATCH_EMPRESA, return_value=7), patch(
            PATCH_MODULO, return_value=False
        ):
            result = PosReciboInterfazContabilidadService.encolar_si_aplica(
                None, recibo
            )
        assert result == {
            "aplica": False,
            "encolado": False,
            "motivo": "sin_modulo_contabilidad",
        }

    def test_anulado_no_encola(self, empresa_contabilidad):
        recibo = _recibo_ingreso()
        recibo.anulado = True
        recibo.save(update_fields=["anulado"])
        result = PosReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)
        assert result["motivo"] == "recibo_anulado"
