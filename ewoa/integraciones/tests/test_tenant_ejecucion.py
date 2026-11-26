"""
Tests contexto tenant integraciones.
"""

from __future__ import annotations

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.services.tenant_ejecucion import resolver_empresa_activa

pytestmark = pytest.mark.django_db


def test_resolver_empresa_inexistente():
    with pytest.raises(IntegracionNegocioError):
        resolver_empresa_activa(999999999)


def test_resolver_empresa_ok():
    empresa = SuscriptorEmpresaFactory()
    loaded = resolver_empresa_activa(empresa.id)
    assert loaded.id == empresa.id
