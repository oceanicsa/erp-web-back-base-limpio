"""Pruebas: trazabilidad aperturas monedero POS."""

import uuid
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.errors.errores_control_diario import PosControlDiarioDatosError
from ewoa.pos.models.bodega_secciones import PosBodegaConfiguracion
from ewoa.pos.models.monedero_apertura import PosMonederoApertura
from ewoa.pos.services.bodega_impresora_services import BodegaImpresoraService
from ewoa.pos.services.monedero_apertura_services import MonederoAperturaService
from ewoa.users.tests.factories import UserFactory


def _user_con_permiso(bodega=None):
    user = UserFactory(
        bodega=bodega,
        username=f"mon_{uuid.uuid4().hex[:20]}",
        email=f"{uuid.uuid4().hex[:12]}@test.local",
    )
    perm = Permission.objects.get(codename="view_poscontroldiario")
    user.user_permissions.add(perm)
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestMonederoAperturaService:
    def test_registrar_crea_fila(self):
        bodega = BodegaFactory()
        user = _user_con_permiso(bodega)
        row = MonederoAperturaService.registrar(
            user,
            bodega_id=bodega.id,
            origen=PosMonederoApertura.ORIGEN_PAGO_POS,
            enviado=True,
            motivo="ok",
            modo_envio=PosMonederoApertura.MODO_TICKET_PRUEBA,
            impresora_id=99,
            monedero_pin=0,
        )
        assert row["id"] is not None
        assert PosMonederoApertura.objects.filter(pk=row["id"]).exists()

    def test_listar_filtra_por_bodega(self):
        bodega = BodegaFactory()
        user = _user_con_permiso(bodega)
        MonederoAperturaService.registrar(
            user,
            bodega_id=bodega.id,
            origen=PosMonederoApertura.ORIGEN_APERTURA_DIA,
            enviado=False,
            motivo="sin_impresora",
        )
        otra = BodegaFactory()
        MonederoAperturaService.registrar(
            user,
            bodega_id=otra.id,
            origen=PosMonederoApertura.ORIGEN_PAGO_POS,
            enviado=True,
            motivo="ok",
        )
        data = MonederoAperturaService.listar(user, bodega_id=bodega.id, limite=50)
        assert len(data) == 1
        assert data[0]["bodega_id"] == bodega.id

    def test_origen_invalido(self):
        user = _user_con_permiso()
        with pytest.raises(PosControlDiarioDatosError):
            MonederoAperturaService.registrar(
                user,
                bodega_id=None,
                origen="invalido",
                enviado=False,
            )


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestBodegaImpresoraAbrirMonedero:
    @patch("ewoa.pos.services.bodega_impresora_services.send_pos_raw_ticket")
    def test_abrir_monedero_registra_trazabilidad(self, mock_send):
        mock_send.return_value = "job-123"
        bodega = BodegaFactory()
        user = _user_con_permiso(bodega)
        PosBodegaConfiguracion.objects.create(
            bodega=bodega,
            impresora_id=42,
            monedero_pin=0,
        )
        out = BodegaImpresoraService.abrir_monedero(
            user,
            bodega_id=bodega.id,
            origen=PosMonederoApertura.ORIGEN_APERTURA_DIA,
        )
        assert out["enviado"] is True
        assert PosMonederoApertura.objects.filter(
            bodega_id=bodega.id,
            origen=PosMonederoApertura.ORIGEN_APERTURA_DIA,
            enviado=True,
        ).exists()

    def test_sin_impresora_registra_fallo(self):
        bodega = BodegaFactory()
        user = _user_con_permiso(bodega)
        out = BodegaImpresoraService.abrir_monedero(
            user,
            bodega_id=bodega.id,
            origen=PosMonederoApertura.ORIGEN_PAGO_POS,
        )
        assert out["enviado"] is False
        assert out["motivo"] == "sin_impresora"
        assert PosMonederoApertura.objects.filter(
            motivo="sin_impresora", origen=PosMonederoApertura.ORIGEN_PAGO_POS
        ).exists()
