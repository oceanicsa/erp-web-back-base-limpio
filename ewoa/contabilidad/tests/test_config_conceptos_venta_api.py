"""API — conceptos de venta / cuentas contables."""

from __future__ import annotations

from uuid import uuid4

import pytest

from ewoa.contabilidad.models.config_conceptos_venta import ConfigConceptosVentaEmpresa
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory

URL = "/api/contabilidad/config-conceptos-venta/"


def _cuenta_detalle(**kwargs):
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "activo": True,
        "cuenta_contable": f"41{uuid4().hex[:6]}",
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


@pytest.mark.django_db
class TestConfigConceptosVentaApi:
    def test_get_devuelve_estructura_vacia(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL)
        assert response.status_code == 200, response.data
        data = response.data["data"]
        assert data["propina"]["cuenta_id"] is None
        assert data["bolsa"]["cuenta_id"] is None
        assert data["domicilio"]["cuenta_id"] is None
        assert data["flete"]["cuenta_id"] is None

    def test_put_guarda_cuentas(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        cuenta_propina = _cuenta_detalle()
        cuenta_bolsa = _cuenta_detalle()

        response = api_client.put(
            URL,
            {"propina": cuenta_propina.id, "bolsa": cuenta_bolsa.id},
            format="json",
        )
        assert response.status_code == 200, response.data
        data = response.data["data"]
        assert data["propina"]["cuenta_id"] == cuenta_propina.id
        assert data["bolsa"]["cuenta_id"] == cuenta_bolsa.id
        assert ConfigConceptosVentaEmpresa.objects.count() == 1

    def test_put_limpia_cuenta(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        cuenta = _cuenta_detalle()
        api_client.put(URL, {"propina": cuenta.id}, format="json")

        response = api_client.put(URL, {"propina": None}, format="json")
        assert response.status_code == 200, response.data
        assert response.data["data"]["propina"]["cuenta_id"] is None
