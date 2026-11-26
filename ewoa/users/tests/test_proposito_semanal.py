from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from ewoa.users.constants.proposito_contenido import (
    PREGUNTA_CAMPO_LABEL,
    PREGUNTA_TITULO,
    TIP_CIERRE,
    TIP_TITULO,
)
from ewoa.users.models import OceanicPropositoEntrega
from ewoa.users.services import proposito_semanal_service as service

pytestmark = pytest.mark.django_db


def _mock_now(mocker, dt: datetime):
    mocker.patch(
        "ewoa.users.services.proposito_semanal_service._now_local",
        return_value=dt,
    )


def _entregar(mocker, user, tipo: str):
    mocker.patch("ewoa.users.services.proposito_semanal_service._enviar_push_entrega")
    service.entregar_proposito_cron(
        tipo=tipo,
        empresa_id=getattr(user, "empresa_id", None),
        forzar=True,
    )


class TestPropositoSemanalService:
    def test_entrega_tip_viernes(self, user, mocker):
        viernes = datetime(2026, 8, 14, 10, 0, tzinfo=ZoneInfo("America/Bogota"))
        _mock_now(mocker, viernes)
        _entregar(mocker, user, OceanicPropositoEntrega.Tipo.TIP)

        estado = service.get_estado_proposito_semanal(user)

        assert estado["tip_semanal"] is not None
        assert estado["tip_semanal"]["titulo"] == TIP_TITULO
        assert estado["tip_semanal"]["cierre"] == TIP_CIERRE
        assert estado["tip_semanal"]["show_card"] is True
        assert OceanicPropositoEntrega.objects.filter(
            tipo=OceanicPropositoEntrega.Tipo.TIP, semana_key="2026-W33"
        ).exists()

    def test_no_entrega_tip_antes_hora(self, user, mocker):
        viernes_temprano = datetime(
            2026, 8, 14, 8, 0, tzinfo=ZoneInfo("America/Bogota")
        )
        _mock_now(mocker, viernes_temprano)

        estado = service.get_estado_proposito_semanal(user)

        assert estado["tip_semanal"] is None
        assert not OceanicPropositoEntrega.objects.filter(
            tipo=OceanicPropositoEntrega.Tipo.TIP
        ).exists()

    def test_seleccion_aleatoria_puede_repetir(self, user, mocker):
        mocker.patch(
            "ewoa.users.services.proposito_semanal_service._enviar_push_entrega"
        )
        mocker.patch(
            "ewoa.users.services.proposito_semanal_service.random.choice",
            side_effect=[5, 5, 12],
        )

        ids = []
        for week in range(3):
            dt = datetime(
                2026, 8, 7 + week * 7, 10, 0, tzinfo=ZoneInfo("America/Bogota")
            )
            _mock_now(mocker, dt)
            service.entregar_proposito_cron(
                tipo=OceanicPropositoEntrega.Tipo.TIP,
                empresa_id=getattr(user, "empresa_id", None),
                forzar=True,
            )
            estado = service.get_estado_proposito_semanal(user)
            ids.append(estado["tip_semanal"]["contenido_id"])

        assert ids == [5, 5, 12]

    def test_marcar_visto_oculta_tarjeta(self, user, mocker):
        viernes = datetime(2026, 8, 14, 10, 0, tzinfo=ZoneInfo("America/Bogota"))
        _mock_now(mocker, viernes)
        _entregar(mocker, user, OceanicPropositoEntrega.Tipo.TIP)

        estado = service.get_estado_proposito_semanal(user)
        entrega_id = estado["tip_semanal"]["id"]
        service.marcar_visto(user, entrega_id)
        estado = service.get_estado_proposito_semanal(user)

        assert estado["tip_semanal"]["visto"] is True
        assert estado["tip_semanal"]["show_card"] is False
        assert len(estado["tips_guardados"]) == 1

    def test_no_entrega_pregunta_antes_hora(self, user, mocker):
        lunes_temprano = datetime(2026, 8, 10, 7, 0, tzinfo=ZoneInfo("America/Bogota"))
        _mock_now(mocker, lunes_temprano)

        estado = service.get_estado_proposito_semanal(user)

        assert estado["pregunta_reflexiva"] is None
        assert not OceanicPropositoEntrega.objects.filter(
            tipo=OceanicPropositoEntrega.Tipo.PREGUNTA
        ).exists()

    def test_guardar_respuesta_privada(self, user, mocker):
        lunes = datetime(2026, 8, 10, 8, 0, tzinfo=ZoneInfo("America/Bogota"))
        _mock_now(mocker, lunes)
        _entregar(mocker, user, OceanicPropositoEntrega.Tipo.PREGUNTA)

        estado = service.get_estado_proposito_semanal(user)

        assert estado["pregunta_reflexiva"]["titulo"] == PREGUNTA_TITULO
        assert estado["pregunta_reflexiva"]["campo_label"] == PREGUNTA_CAMPO_LABEL
        entrega_id = estado["pregunta_reflexiva"]["id"]
        service.guardar_respuesta_reflexiva(user, entrega_id, "Mi reflexión privada")
        estado = service.get_estado_proposito_semanal(user)

        assert estado["pregunta_reflexiva"]["respuesta"] == "Mi reflexión privada"
        assert len(estado["respuestas_guardadas"]) == 1
        assert estado["respuestas_guardadas"][0]["respuesta"] == "Mi reflexión privada"
        assert estado["respuestas_guardadas"][0]["semana_key"] == "2026-W33"
