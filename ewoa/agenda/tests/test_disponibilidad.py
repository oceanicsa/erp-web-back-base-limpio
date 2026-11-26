import pytest

from ewoa.agenda.services.disponibilidad_service import AgendaDisponibilidadService


@pytest.mark.django_db
def test_fechas_resumen_incluye_con_disponibilidad(agenda_base):
    fecha = agenda_base["inicio"].date()
    _libres, dias = AgendaDisponibilidadService.fechas_resumen(
        bodega_id=agenda_base["bodega"].id,
        producto_id=agenda_base["producto"].id,
        desde=fecha,
        hasta=fecha,
        vendedor_id=agenda_base["vendedor"].id,
    )
    assert dias
    assert {"fecha", "con_disponibilidad"} <= dias[0].keys()


@pytest.mark.django_db
def test_slots_paso_igual_duracion_servicio(agenda_base):
    from ewoa.agenda.models import AgendaServicioConfig

    cfg = AgendaServicioConfig.objects.get(producto_id=agenda_base["producto"].id)
    cfg.duracion_minutos = 30
    cfg.save(update_fields=["duracion_minutos"])
    fecha = agenda_base["inicio"].date()
    slots = AgendaDisponibilidadService.slots(
        bodega_id=agenda_base["bodega"].id,
        fecha=fecha,
        producto_id=agenda_base["producto"].id,
        vendedor_id=agenda_base["vendedor"].id,
    )
    libres = [s for s in slots if s.get("disponible")]
    assert len(libres) >= 2
    h0 = libres[0]["inicio"][11:16]
    h1 = libres[1]["inicio"][11:16]
    m0 = int(h0.split(":")[0]) * 60 + int(h0.split(":")[1])
    m1 = int(h1.split(":")[0]) * 60 + int(h1.split(":")[1])
    assert m1 - m0 == 30


@pytest.mark.django_db
def test_slots_respeta_descanso(agenda_base):
    fecha = agenda_base["inicio"].date()
    slots = AgendaDisponibilidadService.slots(
        bodega_id=agenda_base["bodega"].id,
        fecha=fecha,
        producto_id=agenda_base["producto"].id,
        vendedor_id=agenda_base["vendedor"].id,
    )
    assert slots
    for slot in slots:
        if not slot["disponible"]:
            continue
        hora = slot["inicio"][11:16]
        assert hora not in ("12:00", "12:15", "12:30", "12:45")
