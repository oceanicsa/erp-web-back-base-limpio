"""FK users_user.bodega_id huérfana (tenant vs catálogo)."""

from unittest.mock import MagicMock, patch

import pytest

from ewoa.users.utils import (
    bodega_desde_fk_usuario,
    bodega_operativa_en_tenant_para_usuario,
)


def test_bodega_desde_fk_usuario_sin_bodega_id():
    user = MagicMock(bodega_id=None, pk=1)
    user._state.db = "default"
    assert bodega_desde_fk_usuario(user) is None


@pytest.mark.django_db
def test_bodega_desde_fk_usuario_id_huerfano_no_lanza():
    user = MagicMock(bodega_id=999_999_999, pk=6790)
    user._state.db = "default"
    assert bodega_desde_fk_usuario(user) is None


@pytest.mark.django_db
@patch(
    "ewoa.core.services.company_db_resolver.resolve_company_db_alias",
    return_value=None,
)
def test_bodega_operativa_fk_huerfana_no_does_not_exist(_alias):
    user = MagicMock(bodega_id=999_999_999, pk=6790, empresa_id=416)
    user._state.db = "empresa_416"
    with patch(
        "ewoa.users.utils.bodega_desde_fk_usuario",
        return_value=None,
    ):
        assert bodega_operativa_en_tenant_para_usuario(user) is None
