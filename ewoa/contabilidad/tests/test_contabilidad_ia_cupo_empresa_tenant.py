"""Cupo IA: empresa del evento (tenant), no solo user.empresa_id."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from ewoa.contabilidad.services.contabilidad_ia_cupo_service import (
    ContabilidadIaCupoService,
)
from ewoa.users.tests.factories import UserFactory

PATCH_CUPO = (
    "ewoa.contabilidad.services.contabilidad_ia_cupo_service."
    "get_empresa_contabilidad_ia_cupo"
)


@pytest.mark.django_db
def test_cupo_usa_empresa_id_del_tenant_si_usuario_sin_empresa():
    user = UserFactory(is_superuser=True, empresa_id=None)
    payload = {
        "activo": True,
        "limite_mensual": 5000,
        "consumo_mes": 0,
        "restante": 5000,
        "agotado": False,
    }
    with patch(PATCH_CUPO, return_value=payload) as mock_get:
        cupo = ContabilidadIaCupoService.assert_puede_contabilizar(
            user,
            empresa_id=317,
        )
    mock_get.assert_called_once_with(317)
    assert cupo.restante == 5000
