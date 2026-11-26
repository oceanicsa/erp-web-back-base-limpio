import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.users.models import LogroCodigoChoices, OceanicLogro, OceanicRachaVentas
from ewoa.users.services import logro_service
from ewoa.users.services.logro_service import RACHA_VENTAS_META_INICIAL

pytestmark = pytest.mark.django_db


@pytest.fixture
def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class TestLogroOceanicAPI:
    def test_get_me_empty(self, auth_client):
        url = reverse("api:logros_oceanic-me")
        response = auth_client.get(url)

        assert response.status_code == status.HTTP_200_OK
        data = response.data["data"]
        assert data["logros"] == []
        assert data["pending_celebration"] is None

    def test_marcar_modal_visto(self, auth_client, user):
        OceanicLogro.objects.create(
            codigo=LogroCodigoChoices.PRIMERA_VENTA,
            fecha_obtenido=timezone.now(),
            documento_id=10,
            usuario_disparador=user,
            modal_visto=False,
        )

        url = reverse("api:logros_oceanic-marcar-modal-visto")
        response = auth_client.post(url, {"codigo": "primera_venta"}, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["data"]["pending_celebration"] is None
        logro = OceanicLogro.objects.get(codigo=LogroCodigoChoices.PRIMERA_VENTA)
        assert logro.modal_visto is True


class TestLogroService:
    def test_list_logros_pending_modal_for_trigger_user(self, user):
        OceanicLogro.objects.create(
            codigo=LogroCodigoChoices.PRIMERA_VENTA,
            fecha_obtenido=timezone.now(),
            documento_id=1,
            usuario_disparador=user,
            modal_visto=False,
        )

        payload = logro_service.list_logros(user)

        assert payload["pending_celebration"] == "primera_venta"
        assert payload["logros"][0]["show_modal"] is True
        assert payload["logros"][0]["titulo"] == "¡Primera venta registrada! 🎉"
        assert payload["primera_venta_modal"]["boton_primario"] == "Ver mi logro"

    def test_registrar_primera_venta_crea_logro_en_primer_pago_fv(self, user, mocker):
        documento = mocker.Mock()
        documento.id = 42
        tipo = mocker.Mock()
        tipo.clase_documento = TipoDocumentoConstants.CLASE_FACTURA_VENTA
        documento.tipo_de_documento = tipo

        qs_mock = mocker.Mock()
        qs_mock.filter.return_value = qs_mock
        qs_mock.count.return_value = 1
        mocker.patch(
            "ewoa.users.services.logro_service.Documento.objects.filter",
            return_value=qs_mock,
        )

        result = logro_service.registrar_primera_venta_si_aplica(user, documento)

        assert result is not None
        assert result["first_sale"] is True
        assert result["code"] == LogroCodigoChoices.PRIMERA_VENTA
        assert result["titulo"] == "¡Primera venta registrada! 🎉"
        assert result["show_modal"] is True
        logro = OceanicLogro.objects.get(codigo=LogroCodigoChoices.PRIMERA_VENTA)
        assert logro.documento_id == 42
        assert logro.usuario_disparador_id == user.pk
        assert logro.modal_visto is False

    def test_registrar_primera_venta_ignora_segunda_fv(self, user, mocker):
        OceanicLogro.objects.create(
            codigo=LogroCodigoChoices.PRIMERA_VENTA,
            fecha_obtenido=timezone.now(),
            documento_id=1,
            usuario_disparador=user,
            modal_visto=True,
        )
        documento = mocker.Mock()
        documento.id = 99
        tipo = mocker.Mock()
        tipo.clase_documento = TipoDocumentoConstants.CLASE_FACTURA_VENTA
        documento.tipo_de_documento = tipo

        result = logro_service.registrar_primera_venta_si_aplica(user, documento)

        assert result is None

    def test_registrar_primera_venta_ignora_si_no_es_primera_fv_pagada(
        self, user, mocker
    ):
        documento = mocker.Mock()
        documento.id = 50
        tipo = mocker.Mock()
        tipo.clase_documento = TipoDocumentoConstants.CLASE_FACTURA_VENTA
        documento.tipo_de_documento = tipo

        qs_mock = mocker.Mock()
        qs_mock.filter.return_value = qs_mock
        qs_mock.count.return_value = 2
        mocker.patch(
            "ewoa.users.services.logro_service.Documento.objects.filter",
            return_value=qs_mock,
        )

        result = logro_service.registrar_primera_venta_si_aplica(user, documento)

        assert result is None
        assert not OceanicLogro.objects.filter(
            codigo=LogroCodigoChoices.PRIMERA_VENTA
        ).exists()

    def test_registrar_primera_venta_ignora_documento_no_fv(self, user, mocker):
        documento = mocker.Mock()
        documento.id = 60
        tipo = mocker.Mock()
        tipo.clase_documento = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
        documento.tipo_de_documento = tipo

        result = logro_service.registrar_primera_venta_si_aplica(user, documento)

        assert result is None


class TestRachaVentasService:
    def test_list_logros_incluye_racha_default(self, user):
        payload = logro_service.list_logros(user)
        assert payload["racha_ventas"]["contador_actual"] == 0
        assert payload["racha_ventas"]["faltan"] == RACHA_VENTAS_META_INICIAL

    def test_reset_racha_tras_gap_15_dias(self, user, mocker):
        documento = mocker.Mock()
        documento.id = 99
        documento.tipo_de_documento.clase_documento = (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )

        OceanicRachaVentas.objects.create(
            pk=1,
            contador_actual=5,
            ultima_venta_en=timezone.now() - timezone.timedelta(days=20),
        )

        result = logro_service.actualizar_racha_ventas_si_aplica(user, documento)

        assert result is not None
        assert result["contador_actual"] == 1
        assert result["faltan"] == 9

    def test_completa_racha_crea_insignia(self, user, mocker):
        documento = mocker.Mock()
        documento.id = 100
        documento.tipo_de_documento.clase_documento = (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )

        OceanicRachaVentas.objects.create(
            pk=1,
            contador_actual=9,
            ultima_venta_en=timezone.now(),
        )

        mocker.patch(
            "ewoa.users.services.logro_service.schedule_after_commit",
            side_effect=lambda cb: cb(),
        )
        push_mock = mocker.patch(
            "ewoa.core.services.notification_service.enviar_notificacion_usuario"
        )

        result = logro_service.actualizar_racha_ventas_si_aplica(user, documento)

        assert result["completada_reciente"] is True
        assert result["contador_actual"] == 10
        assert result["meta"] == 100
        assert result["faltan"] == 90
        assert OceanicLogro.objects.filter(
            codigo=LogroCodigoChoices.RACHA_10_VENTAS
        ).exists()
        push_mock.assert_called_once()
        assert push_mock.call_args[0][1] == "¡Racha de 10 ventas! 🔥"
        assert "10 ventas seguidas" in push_mock.call_args[0][2]
