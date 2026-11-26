"""Tests para estado de acceso de usuarios."""

from datetime import timedelta

import pytest
from django.utils import timezone

from ewoa.users.restablecer_pass import RestablecerPass, RestablecerPassChoices
from ewoa.users.services.estado_acceso_usuario_service import (
    resolve_estado_acceso_usuario,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_estado_acceso_ha_ingresado():
    user = UserFactory(is_active=True, last_login=timezone.now())
    estado = resolve_estado_acceso_usuario(user)
    assert estado["estado_acceso_codigo"] == "ha_ingresado"
    assert estado["puede_reenviar_activacion"] is False


@pytest.mark.django_db
def test_estado_acceso_pendiente_activacion():
    user = UserFactory(is_active=True, last_login=None)
    estado = resolve_estado_acceso_usuario(user)
    assert estado["estado_acceso_codigo"] == "pendiente_activacion"
    assert estado["puede_reenviar_activacion"] is True


@pytest.mark.django_db
def test_estado_acceso_invitado_existente():
    email_base = "invitado@empresa.com"
    UserFactory(email=f"1_{email_base}", is_active=True, last_login=timezone.now())
    nuevo = UserFactory(email=f"2_{email_base}", is_active=True, last_login=None)
    estado = resolve_estado_acceso_usuario(nuevo)
    assert estado["estado_acceso_codigo"] == "invitado_existente"
    assert estado["puede_reenviar_activacion"] is True


@pytest.mark.django_db
def test_estado_acceso_contrasena_asignada_sin_ingreso():
    user = UserFactory(is_active=True, last_login=None)
    RestablecerPass.objects.create(
        user=user,
        token="tok-test",
        expiracion=timezone.now() + timedelta(hours=1),
        estado=RestablecerPassChoices.PROCESADO,
        es_activacion_inicial=True,
    )
    estado = resolve_estado_acceso_usuario(user)
    assert estado["estado_acceso_codigo"] == "contrasena_sin_ingreso"
    assert estado["puede_reenviar_activacion"] is False
