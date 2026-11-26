from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from ewoa.users.models import OceanicDiplomaNotificacionVisto, OceanicDiplomaPrimerMes
from ewoa.users.services import diploma_primer_mes_service as service

pytestmark = pytest.mark.django_db

FECHA_REGISTRO = datetime(2026, 6, 1, tzinfo=ZoneInfo("America/Bogota"))


class TestDiplomaPrimerMesService:
    def test_entrega_diploma_con_actividad(self, user, mocker):
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.get_fecha_registro_cuenta",
            return_value=FECHA_REGISTRO,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._contar_movimientos_periodo",
            return_value=5,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._enviar_push_diploma"
        )

        estado = service.get_estado_diploma_primer_mes(user)
        diploma = estado["diploma_primer_mes"]

        assert diploma is not None
        assert diploma["estado"] == OceanicDiplomaPrimerMes.Estado.ENTREGADO
        assert diploma["disponible_descarga"] is True
        assert diploma["notificacion"]["titulo"] == service.NOTIF_TITULO
        assert diploma["notificacion"]["show_card"] is True
        assert len(diploma["estadisticas"]) <= 4
        assert diploma["estadisticas"][0]["etiqueta"] == "Fecha de inicio"

    def test_push_entrega_incluye_boton_descarga(self, user, mocker):
        push_mock = mocker.patch(
            "ewoa.core.services.notification_service.enviar_notificacion_usuario"
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.schedule_after_commit",
            side_effect=lambda fn: fn(),
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.get_fecha_registro_cuenta",
            return_value=FECHA_REGISTRO,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._contar_movimientos_periodo",
            return_value=2,
        )

        service.get_estado_diploma_primer_mes(user)

        assert push_mock.call_args.kwargs["boton"] == service.NOTIF_BOTON

    def test_push_reactivacion_sin_boton_descarga(self, user, mocker):
        push_mock = mocker.patch(
            "ewoa.core.services.notification_service.enviar_notificacion_usuario"
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.schedule_after_commit",
            side_effect=lambda fn: fn(),
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.get_fecha_registro_cuenta",
            return_value=FECHA_REGISTRO,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._contar_movimientos_periodo",
            return_value=0,
        )

        service.get_estado_diploma_primer_mes(user)

        assert "boton" not in push_mock.call_args.kwargs

    def test_reactivacion_sin_actividad(self, user, mocker):
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.get_fecha_registro_cuenta",
            return_value=FECHA_REGISTRO,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._contar_movimientos_periodo",
            return_value=0,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._enviar_push_diploma"
        )

        estado = service.get_estado_diploma_primer_mes(user)
        diploma = estado["diploma_primer_mes"]

        assert diploma["estado"] == OceanicDiplomaPrimerMes.Estado.REACTIVACION
        assert diploma["disponible_descarga"] is False
        assert diploma["diploma_texto"] is None

    def test_upgrade_reactivacion_a_entregado(self, user, mocker):
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.get_fecha_registro_cuenta",
            return_value=FECHA_REGISTRO,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._enviar_push_diploma"
        )
        contar_mock = mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._contar_movimientos_periodo",
            side_effect=[0, 3],
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._calcular_estadisticas_periodo",
            return_value={
                "movimientos": 3,
                "ventas": 2,
                "clientes_atendidos": 1,
                "unidades_vendidas": 4,
            },
        )

        estado_inicial = service.get_estado_diploma_primer_mes(user)
        assert (
            estado_inicial["diploma_primer_mes"]["estado"]
            == OceanicDiplomaPrimerMes.Estado.REACTIVACION
        )

        estado_final = service.get_estado_diploma_primer_mes(user)
        diploma = estado_final["diploma_primer_mes"]

        assert contar_mock.call_count == 2
        assert diploma["estado"] == OceanicDiplomaPrimerMes.Estado.ENTREGADO
        assert diploma["disponible_descarga"] is True
        assert diploma["diploma_texto"] is not None

    def test_marcar_notificacion_vista(self, user, mocker):
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.get_fecha_registro_cuenta",
            return_value=FECHA_REGISTRO,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._contar_movimientos_periodo",
            return_value=3,
        )
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service._enviar_push_diploma"
        )

        estado = service.get_estado_diploma_primer_mes(user)
        diploma_id = estado["diploma_primer_mes"]["id"]
        service.marcar_notificacion_vista(user, diploma_id)
        estado = service.get_estado_diploma_primer_mes(user)

        assert estado["diploma_primer_mes"]["notificacion"]["vista"] is True
        assert estado["diploma_primer_mes"]["notificacion"]["show_card"] is False
        assert OceanicDiplomaNotificacionVisto.objects.filter(usuario=user).count() == 1

    def test_no_procesa_antes_30_dias(self, user, mocker):
        hace_10 = timezone.now() - timedelta(days=10)
        mocker.patch(
            "ewoa.users.services.diploma_primer_mes_service.get_fecha_registro_cuenta",
            return_value=hace_10,
        )

        estado = service.get_estado_diploma_primer_mes(user)

        assert estado["diploma_primer_mes"] is None
        assert not OceanicDiplomaPrimerMes.objects.exists()
