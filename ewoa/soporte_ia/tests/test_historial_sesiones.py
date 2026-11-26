"""Historial de conversaciones del agente de soporte."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.soporte_ia.models.conversacion import (
    SoporteIaConversacion,
    SoporteIaMensaje,
    SoporteIaRolMensaje,
)
from ewoa.users.tests.factories import UserFactory


@pytest.fixture
def api_client():
    return APIClient()


def _grant_soporte_perm(user):
    perm = Permission.objects.get(
        codename="use_agente_soporte",
        content_type__app_label="soporte_ia",
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_historial_lista_preview_y_orden(api_client):
    user = UserFactory()
    _grant_soporte_perm(user)
    api_client.force_authenticate(user=user)

    vieja = SoporteIaConversacion.objects.create(usuario=user)
    SoporteIaMensaje.objects.create(
        conversacion=vieja,
        rol=SoporteIaRolMensaje.USER,
        contenido="¿Cómo configuro la resolución DIAN?",
    )
    SoporteIaConversacion.objects.filter(pk=vieja.pk).update(
        updated_at=timezone.now() - timezone.timedelta(days=2)
    )

    nueva = SoporteIaConversacion.objects.create(usuario=user)
    SoporteIaMensaje.objects.create(
        conversacion=nueva,
        rol=SoporteIaRolMensaje.USER,
        contenido="Error al enviar nota crédito",
    )

    url = reverse("api:soporte_ia:soporte-ia-sesiones-historial")
    response = api_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    data = response.data["data"]
    assert len(data) >= 2
    assert data[0]["sesion_id"] == nueva.pk
    assert data[0]["preview"] == "Error al enviar nota crédito"
    assert data[1]["sesion_id"] == vieja.pk
    assert "DIAN" in data[1]["preview"]
