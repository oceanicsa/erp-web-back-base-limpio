import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.on_prem_bootstrap import (
    bootstrap_on_prem_catalog,
    default_database_meta,
)
from ewoa.core.tests.factories import UserFactory


@pytest.mark.django_db
def test_bootstrap_crea_empresa_en_misma_bd():
    with override_settings(ERP_SINGLE_TENANT=True):
        meta = default_database_meta()
        _, empresa = bootstrap_on_prem_catalog(
            nit="900100200",
            razon_social="Prueba On Prem",
            suscriptor_identificacion="ONPREMTEST",
            suscriptor_nombre="Suscriptor Test",
            suscriptor_email="sub@test.local",
            empresa_email="emp@test.local",
        )
    assert empresa.bd_schema == meta["bd_schema"]
    assert SuscriptorEmpresa.objects.count() == 1


@pytest.mark.django_db
def test_switch_company_403_single_tenant():
    user = UserFactory()
    client = APIClient()
    client.force_authenticate(user=user)
    with override_settings(ERP_SINGLE_TENANT=True):
        response = client.post(
            "/api/auth/switch-company/",
            {"nit_empresa": "123"},
            format="json",
        )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "AUTH_011"