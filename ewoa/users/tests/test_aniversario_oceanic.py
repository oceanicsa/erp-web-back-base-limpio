import pytest
from dateutil.relativedelta import relativedelta
from django.utils import timezone

from ewoa.users.models import LogroCodigoChoices, OceanicLogro
from ewoa.users.services import aniversario_service

pytestmark = pytest.mark.django_db


class TestAniversarioService:
    def test_registra_hito_3m(self, user, mocker):
        fecha_registro = timezone.now() - relativedelta(months=3, days=1)
        mocker.patch(
            "ewoa.users.services.aniversario_service._get_fecha_registro_cuenta",
            return_value=fecha_registro,
        )
        mocker.patch(
            "ewoa.users.services.aniversario_service._contar_movimientos_tenant",
            return_value=12,
        )
        mocker.patch(
            "ewoa.users.services.aniversario_service.schedule_after_commit",
            side_effect=lambda cb: cb(),
        )
        push_mock = mocker.patch(
            "ewoa.users.services.aniversario_service._enviar_push_aniversario"
        )

        payload = aniversario_service.evaluar_y_registrar_aniversarios(user)

        assert payload is not None
        assert payload["codigo"] == LogroCodigoChoices.CUMPLEANOS_3M
        assert payload["presentacion"] == "simple"
        assert payload["total_movimientos"] == 12
        assert OceanicLogro.objects.filter(
            codigo=LogroCodigoChoices.CUMPLEANOS_3M
        ).exists()
        push_mock.assert_called_once()

    def test_registra_hito_6m(self, user, mocker):
        fecha_registro = timezone.now() - relativedelta(months=6, days=1)
        mocker.patch(
            "ewoa.users.services.aniversario_service._get_fecha_registro_cuenta",
            return_value=fecha_registro,
        )
        mocker.patch(
            "ewoa.users.services.aniversario_service._contar_movimientos_tenant",
            return_value=12,
        )
        mocker.patch(
            "ewoa.users.services.aniversario_service.schedule_after_commit",
            side_effect=lambda cb: cb(),
        )
        push_mock = mocker.patch(
            "ewoa.users.services.aniversario_service._enviar_push_aniversario"
        )

        payload = aniversario_service.evaluar_y_registrar_aniversarios(user)

        assert payload is not None
        assert payload["codigo"] == LogroCodigoChoices.CUMPLEANOS_3M
        assert OceanicLogro.objects.filter(
            codigo=LogroCodigoChoices.CUMPLEANOS_3M
        ).exists()
        assert OceanicLogro.objects.filter(
            codigo=LogroCodigoChoices.CUMPLEANOS_6M
        ).exists()
        assert push_mock.call_count == 2

        OceanicLogro.objects.filter(codigo=LogroCodigoChoices.CUMPLEANOS_3M).update(
            modal_visto=True
        )
        payload_6m = aniversario_service.get_aniversario_pendiente(user)
        assert payload_6m is not None
        assert payload_6m["codigo"] == LogroCodigoChoices.CUMPLEANOS_6M
        assert payload_6m["presentacion"] == "simple"
        assert payload_6m["total_movimientos"] == 12

    def test_copy_baja_actividad_sin_cifras(self, user, mocker):
        fecha_registro = timezone.now() - relativedelta(months=6, days=2)
        mocker.patch(
            "ewoa.users.services.aniversario_service._get_fecha_registro_cuenta",
            return_value=fecha_registro,
        )
        mocker.patch(
            "ewoa.users.services.aniversario_service._contar_movimientos_tenant",
            return_value=1,
        )
        mocker.patch("ewoa.users.services.aniversario_service._enviar_push_aniversario")

        payload = aniversario_service.evaluar_y_registrar_aniversarios(user)

        assert payload is not None
        assert payload["total_movimientos"] is None
        assert payload["baja_actividad"] is True
        assert "{X}" not in payload["cuerpo"]

    def test_prioriza_hito_menor_pendiente(self, user, mocker):
        fecha_registro = timezone.now() - relativedelta(years=3, days=2)
        mocker.patch(
            "ewoa.users.services.aniversario_service._get_fecha_registro_cuenta",
            return_value=fecha_registro,
        )
        mocker.patch(
            "ewoa.users.services.aniversario_service._contar_movimientos_tenant",
            return_value=50,
        )
        mocker.patch("ewoa.users.services.aniversario_service._enviar_push_aniversario")

        payload = aniversario_service.evaluar_y_registrar_aniversarios(user)

        assert payload["codigo"] == LogroCodigoChoices.CUMPLEANOS_3M
        assert payload["presentacion"] == "simple"
        assert OceanicLogro.objects.filter(
            codigo=LogroCodigoChoices.CUMPLEANOS_3A
        ).exists()
