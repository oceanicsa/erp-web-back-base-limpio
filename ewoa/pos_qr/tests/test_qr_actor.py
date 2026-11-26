"""Usuario servicio QR — sync tenant."""

from unittest.mock import patch

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.pos_qr.services.qr_actor import get_qr_service_user


@pytest.mark.django_db
def test_get_qr_service_user_sincroniza_tenant(user):
    empresa = SuscriptorEmpresaFactory()
    user.empresa_id = empresa.id
    user.is_active = True
    user.save(update_fields=["empresa_id", "is_active"])

    with patch(
        "ewoa.pos_qr.services.qr_actor._sync_qr_service_user_to_tenant"
    ) as mock_sync:
        resolved = get_qr_service_user(empresa_id=empresa.id)

    assert resolved.pk == user.pk
    mock_sync.assert_called_once_with(resolved)
