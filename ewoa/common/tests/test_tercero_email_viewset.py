"""Pruebas del listado de correos de tercero (filtro por tercero)."""

import pytest

from ewoa.common.models.tercero import TerceroEmail
from ewoa.common.tests.factories import TerceroFactory


@pytest.mark.django_db
class TestTerceroEmailViewSetList:
    URL = "/api/general/tercero-email/"

    def test_list_filtra_por_tercero(self, api_client, admin):
        tercero_a = TerceroFactory()
        tercero_b = TerceroFactory()
        email_a = TerceroEmail.objects.create(
            tercero=tercero_a,
            email="cartera.a@example.com",
            notificacion_cartera=True,
        )
        TerceroEmail.objects.create(
            tercero=tercero_b,
            email="cartera.b@example.com",
            notificacion_cartera=True,
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(self.URL, {"tercero": tercero_a.id})

        assert response.status_code == 200
        results = response.data["results"]
        assert len(results) == 1
        assert results[0]["id"] == email_a.id
        assert results[0]["email"] == "cartera.a@example.com"
        assert results[0]["tercero"] == tercero_a.id

    def test_list_filtra_por_notificacion_cartera(self, api_client, admin):
        tercero = TerceroFactory()
        email_cartera = TerceroEmail.objects.create(
            tercero=tercero,
            email="cartera@example.com",
            notificacion_cartera=True,
        )
        TerceroEmail.objects.create(
            tercero=tercero,
            email="otro@example.com",
            notificacion_cartera=False,
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(
            self.URL,
            {"tercero": tercero.id, "notificacion_cartera": "true"},
        )

        assert response.status_code == 200
        results = response.data["results"]
        assert len(results) == 1
        assert results[0]["id"] == email_cartera.id

    def test_list_filtra_por_tercero_y_envio_factura_electronica(
        self, api_client, admin
    ):
        """Caso facturación: solo correos FE del tercero consultado."""
        tercero_a = TerceroFactory()
        tercero_b = TerceroFactory()
        email_fe_a = TerceroEmail.objects.create(
            tercero=tercero_a,
            email="factura.a@example.com",
            envio_factura_electronica=True,
        )
        TerceroEmail.objects.create(
            tercero=tercero_a,
            email="sin.fe.a@example.com",
            envio_factura_electronica=False,
        )
        TerceroEmail.objects.create(
            tercero=tercero_b,
            email="factura.b@example.com",
            envio_factura_electronica=True,
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(
            self.URL,
            {"tercero": tercero_a.id, "envio_factura_electronica": "true"},
        )

        assert response.status_code == 200
        results = response.data["results"]
        assert len(results) == 1
        assert results[0]["id"] == email_fe_a.id
        assert results[0]["email"] == "factura.a@example.com"
