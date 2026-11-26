"""Pruebas — eliminación de cuentas concepto información exógena DIAN (tenant ERP)."""

import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.dian_exogena import DianExogenaCuentaContable
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaCuentaContableFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/cuenta/"


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
def test_delete_exitoso_retorna_200_y_datos(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(
        modo_calculo_valor="DC",
        columna_destino="M",
    )
    registro_id = registro.id
    concepto_id = registro.concepto_id
    cuenta_id = registro.cuenta_contable_id

    response = api_client.delete(f"{URL}{registro_id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Cuenta Concepto eliminada exitosamente"
    data = response.data["data"]
    assert data["id"] == registro_id
    assert data["concepto"] == concepto_id
    assert data["cuenta_contable"] == cuenta_id
    assert data["modo_calculo_valor"] == "DC"
    assert data["columna_destino"] == "M"
    for campo in (
        "concepto_desc",
        "cuenta_contable_cod",
        "cuenta_contable_desc",
    ):
        assert campo in data
    assert not DianExogenaCuentaContable.objects.filter(pk=registro_id).exists()


@pytest.mark.django_db
def test_delete_id_inexistente_exocue_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    before = DianExogenaCuentaContable.objects.count()

    response = api_client.delete(f"{URL}999999/")

    assert response.status_code == 404
    assert _error_code(response) == "EXOCUE_003"
    assert DianExogenaCuentaContable.objects.count() == before


@pytest.mark.django_db
def test_delete_sin_permiso_exocue_001(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = DianExogenaCuentaContableFactory()

    response = api_client.delete(f"{URL}{registro.id}/")

    assert response.status_code == 403
    assert _error_code(response) == "EXOCUE_001"
    assert DianExogenaCuentaContable.objects.filter(pk=registro.pk).exists()


@pytest.mark.django_db
@pytest.mark.auditlog
def test_delete_exitoso_registra_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()
    before = LogEntry.objects.count()

    response = api_client.delete(f"{URL}{registro.id}/")

    assert response.status_code == 200
    assert LogEntry.objects.count() == before + 1
