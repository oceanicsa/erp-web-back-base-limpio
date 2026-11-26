from __future__ import annotations

from datetime import datetime, time, timedelta
from unittest.mock import patch

import pytest

from ewoa.agenda.models import (
    AgendaBodegaConfig,
    AgendaHorarioDia,
    AgendaVendedorBodega,
)
from ewoa.agenda.services.config_service import AgendaConfigService
from ewoa.agenda.services.disponibilidad_service import AgendaDisponibilidadService
from ewoa.agenda.services.time_utils import now_bogota
from ewoa.common.tests.factories import (
    CiudadFactory,
    TipoDeIdentificacionFactory,
    VendedoresFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory, ProductoFactory

RUTA_QR_USER = "ewoa.pos_qr.services.qr_actor.get_qr_service_user"


@pytest.fixture
def agenda_base(db):
    config = AgendaConfigService.get_or_create()
    config.pedir_profesional = True
    config.antelacion_reserva_horas = 0
    config.save()
    bodega = BodegaFactory()
    AgendaBodegaConfig.objects.create(bodega=bodega, activa=True)
    for dia in range(7):
        AgendaHorarioDia.objects.create(
            bodega=bodega,
            dia_semana=dia,
            hora_apertura=time(8, 0),
            hora_cierre=time(18, 0),
            descanso_inicio=time(12, 0),
            descanso_fin=time(13, 0),
        )
    producto = ProductoFactory(maneja_existencias=False)
    from ewoa.agenda.models import AgendaServicioConfig

    AgendaServicioConfig.objects.create(
        producto=producto,
        duracion_minutos=60,
        agendable=True,
    )
    vend = VendedoresFactory()
    AgendaVendedorBodega.objects.create(bodega=bodega, vendedor=vend, activo=True)
    fecha_slot = (now_bogota() + timedelta(days=1)).date()
    slots = AgendaDisponibilidadService.slots(
        bodega_id=bodega.id,
        fecha=fecha_slot,
        producto_id=producto.id,
        vendedor_id=vend.id,
    )
    disponibles = [s for s in slots if s.get("disponible")]
    if disponibles:
        inicio = datetime.fromisoformat(disponibles[0]["inicio"])
    else:
        inicio = now_bogota().replace(hour=10, minute=0, second=0, microsecond=0)
        if inicio < now_bogota():
            inicio = now_bogota() + timedelta(hours=1)
            inicio = inicio.replace(minute=0, second=0, microsecond=0)
    return {
        "config": config,
        "bodega": bodega,
        "sede": bodega,
        "producto": producto,
        "vendedor": vend,
        "inicio": inicio,
    }


@pytest.fixture
def agenda_cliente_form(db):
    return {
        "tipo_identificacion_id": TipoDeIdentificacionFactory().id,
        "ciudad_id": CiudadFactory().id,
        "nombre": "Cliente",
        "correo": "cliente@example.com",
        "celular": "3001234567",
    }


@pytest.fixture
def agenda_cita_base(agenda_base):  # pylint: disable=redefined-outer-name
    return {
        "producto_id": agenda_base["producto"].id,
        "bodega_id": agenda_base["bodega"].id,
        "sede_id": agenda_base["bodega"].id,
        "vendedor_id": agenda_base["vendedor"].id,
        "inicio": agenda_base["inicio"],
    }


@pytest.fixture
def user(db, django_user_model):
    return django_user_model.objects.create_user(
        username="agenda_user",
        email="agenda@test.com",
        password="testpass123",
    )


@pytest.fixture(autouse=True)
def mock_qr_user(user):  # pylint: disable=redefined-outer-name
    with patch(RUTA_QR_USER, return_value=user):
        yield
