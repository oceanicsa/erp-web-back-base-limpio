"""API parametrización inicial — proceso diario."""

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.pos.constants import (
    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
    CONFIG_USA_PROCESO_DIARIO,
    TIPO_OPERACION_RESTAURANTE,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.api
@patch(
    "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
    return_value="default",
)
def test_patch_proceso_diario_activa_flags(_mock_db):
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa=empresa)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.patch(
        "/api/parametrizacion-inicial/proceso-diario/",
        {"maneja_caja_diaria": True},
        format="json",
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["usa_proceso_diario"] is True
    assert data["tipo_operacion"] == "retail"
    row = ConfiguracionGeneral.objects.get(configuracion=CONFIG_USA_PROCESO_DIARIO)
    assert row.valor_booleano is True


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.api
@patch(
    "ewoa.core.services.parametrizacion_inicial_service._company_db_alias_for_request",
    return_value="default",
)
def test_patch_parcial_preserva_modo_restaurante(_mock_db):
    ConfiguracionGeneralFactory(
        configuracion=CONFIG_USA_PROCESO_DIARIO,
        valor_booleano=True,
    )
    ConfiguracionGeneralFactory(
        configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
        valor_texto=TIPO_OPERACION_RESTAURANTE,
    )
    empresa = SuscriptorEmpresaFactory()
    user = UserFactory(empresa=empresa)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.patch(
        "/api/parametrizacion-inicial/proceso-diario/",
        {"maneja_caja_diaria": True},
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["data"]["tipo_operacion"] == TIPO_OPERACION_RESTAURANTE
