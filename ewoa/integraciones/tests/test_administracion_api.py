"""
Tests API admin integraciones (sesión ERP).
"""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_admin_clientes_requiere_staff():
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=False)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get("/api/integraciones/admin/clientes/")
    assert response.status_code == 403


def test_admin_clientes_lista_staff():
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa_id=empresa.id, is_staff=True)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get("/api/integraciones/admin/clientes/")
    assert response.status_code == 200
    assert "data" in response.json()
