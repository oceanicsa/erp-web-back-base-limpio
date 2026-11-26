"""Sesión nueva del agente de soporte."""

import pytest
from django.contrib.auth.models import Permission
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.soporte_ia.models.conversacion import SoporteIaConversacion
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
def test_post_nueva_sesion_crea_id_distinto(api_client):
    user = UserFactory()
    _grant_soporte_perm(user)
    api_client.force_authenticate(user=user)

    vieja = SoporteIaConversacion.objects.create(usuario=user)
    url = reverse("api:soporte_ia:soporte-ia-sesiones-nueva")
    response = api_client.post(url)

    assert response.status_code == status.HTTP_201_CREATED
    nueva_id = response.data["data"]["sesion_id"]
    assert nueva_id != vieja.pk

    list_url = reverse("api:soporte_ia:soporte-ia-sesiones-list")
    list_res = api_client.get(list_url)
    assert list_res.status_code == status.HTTP_200_OK
    assert list_res.data["data"]["sesion_id"] == nueva_id
    assert list_res.data["data"]["mensajes"] == []
