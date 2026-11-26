"""Rechazo por duplicado de negocio en entrada."""

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory, TerceroFactory
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.users.tests.factories import UserFactory
from ewoa.integraciones.services.integracion_entrada_tercero_service import (
    IntegracionEntradaTerceroService,
)
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa

pytestmark = pytest.mark.django_db


def test_tercero_entrada_rechaza_identificacion_duplicada():
    empresa = SuscriptorEmpresaFactory()
    bind_tenant_context_for_empresa(empresa)
    TerceroFactory(identificacion="900111222")
    user = UserFactory()

    with pytest.raises(IntegracionNegocioError) as exc:
        IntegracionEntradaTerceroService._aplicar_uno(
            user=user,
            raw={
                "identificacion": "900111222",
                "nombre": "Otro nombre",
                "es_cliente": True,
            },
            db_alias="default",
        )
    assert exc.value.code == "INTEGRACION_TERCERO_DUPLICADO"
