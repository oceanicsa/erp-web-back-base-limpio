from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ewoa.users.models import OceanicWrappedEntrega, OceanicWrappedVisto
from ewoa.users.services import oceanic_wrapped_service as service

pytestmark = pytest.mark.django_db

SAMPLE_STATS = {
    "mes_key": "2026-07",
    "mes_nombre": "Julio",
    "mes_siguiente_nombre": "Agosto",
    "movimientos_mes": 12,
    "ventas_mes": 8,
    "tarjetas": [
        {
            "id": "intro",
            "titulo": "Así fue tu Julio en Oceanic 🌊",
            "cuerpo": "",
            "highlight": "Julio",
            "bg_color": "#0B2447",
        },
        {
            "id": "cierre",
            "titulo": "",
            "cuerpo": "Gracias por construir tu negocio con nosotros este mes. Vamos por Agosto.",
            "highlight": "Agosto",
            "bg_color": "#0B2447",
            "show_share": True,
        },
    ],
    "share": {
        "mes_nombre": "Julio",
        "producto": "Café premium",
        "mejor_dia_ventas": 5,
        "movimientos": 12,
        "racha_dias": 4,
    },
}


def _mock_now(mocker, dt):
    mocker.patch(
        "ewoa.users.services.oceanic_wrapped_service._now_local",
        return_value=dt,
    )


class TestOceanicWrappedService:
    def test_genera_wrapped_mes_cerrado(self, user, mocker):
        agosto = datetime(2026, 8, 5, 10, 0, tzinfo=ZoneInfo("America/Bogota"))
        _mock_now(mocker, agosto)
        mocker.patch(
            "ewoa.users.services.oceanic_wrapped_service._calcular_stats",
            return_value=SAMPLE_STATS,
        )
        mocker.patch("ewoa.users.services.oceanic_wrapped_service._enviar_push_wrapped")

        assert service.generar_wrapped_cron(forzar_mes=(2026, 7)) is True
        estado = service.get_estado_oceanic_wrapped(user)

        wrapped = estado["wrapped_mensual"]
        assert wrapped is not None
        assert wrapped["mes_nombre"] == "Julio"
        assert wrapped["tarjetas"][0]["titulo"] == "Así fue tu Julio en Oceanic 🌊"
        assert OceanicWrappedEntrega.objects.filter(mes_key="2026-07").exists()

    def test_marcar_visto_oculta_stories(self, user, mocker):
        agosto = datetime(2026, 8, 2, 9, 0, tzinfo=ZoneInfo("America/Bogota"))
        _mock_now(mocker, agosto)
        mocker.patch(
            "ewoa.users.services.oceanic_wrapped_service._calcular_stats",
            return_value=SAMPLE_STATS,
        )
        mocker.patch("ewoa.users.services.oceanic_wrapped_service._enviar_push_wrapped")
        service.generar_wrapped_cron(forzar_mes=(2026, 7))

        estado = service.get_estado_oceanic_wrapped(user)
        entrega_id = estado["wrapped_mensual"]["id"]
        service.marcar_visto(user, entrega_id)
        estado = service.get_estado_oceanic_wrapped(user)

        assert estado["wrapped_mensual"]["visto"] is True
        assert estado["wrapped_mensual"]["show_stories"] is False
        assert OceanicWrappedVisto.objects.filter(usuario=user).count() == 1

    def test_sin_movimientos_no_genera(self, user, mocker):
        agosto = datetime(2026, 8, 1, 8, 0, tzinfo=ZoneInfo("America/Bogota"))
        _mock_now(mocker, agosto)
        mocker.patch(
            "ewoa.users.services.oceanic_wrapped_service._calcular_stats",
            return_value=None,
        )

        assert service.generar_wrapped_cron(forzar_mes=(2026, 7)) is False
        estado = service.get_estado_oceanic_wrapped(user)

        assert estado["wrapped_mensual"] is None
        assert not OceanicWrappedEntrega.objects.exists()
