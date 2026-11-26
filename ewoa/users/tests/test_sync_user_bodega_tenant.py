"""Sincronización de bodega del usuario catálogo → tenant."""

from unittest.mock import patch

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory
from ewoa.users.utils import sync_user_to_company_db


@pytest.mark.django_db
@patch("ewoa.users.utils.forzar_empresa_bodega_usuario_en_tenant", return_value=True)
@patch("ewoa.users.utils.company_db_table_exists", return_value=True)
@patch(
    "ewoa.core.services.company_db_resolver.resolve_company_db_alias",
    return_value="default",
)
def test_sync_user_siempre_fuerza_bodega_en_tenant(
    _alias, _table_exists, mock_forzar
):
    empresa = SuscriptorEmpresaFactory()
    bodega = BodegaFactory(activo=True)
    user = UserFactory(empresa=empresa, bodega=bodega)

    sync_user_to_company_db(user)

    mock_forzar.assert_called_once()
    assert mock_forzar.call_args.kwargs["empresa_id"] == empresa.id
