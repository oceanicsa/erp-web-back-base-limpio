"""Bodega operativa: tenant desfasado vs catálogo (multi-DB)."""

from unittest.mock import MagicMock, patch

import pytest

from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega_usuario,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.common.tests.factories import CentroDeCostoFactory
from ewoa.inventory.tests.factories import BodegaFactory, DocumentoFactory
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_centro_costo_usa_bodega_resuelta_desde_catalogo_si_tenant_sin_fk():
    centro = CentroDeCostoFactory(activo=True)
    bodega = BodegaFactory(centro_costo=centro)
    usuario = UserFactory(bodega=None)
    documento = DocumentoFactory(usuario=usuario)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    with patch(
        "ewoa.users.utils.bodega_operativa_en_tenant_para_usuario",
        return_value=bodega,
    ):
        cc_id = centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=cuenta,
            contexto="En FV TEST-1, la línea 1",
        )

    assert cc_id == centro.id


@pytest.mark.django_db
def test_bodega_operativa_sin_catalogo_ni_tenant_devuelve_none():
    from ewoa.users.utils import bodega_operativa_en_tenant_para_usuario

    usuario = UserFactory(bodega=None, empresa=None)
    assert bodega_operativa_en_tenant_para_usuario(usuario) is None


@pytest.mark.django_db
def test_centro_costo_sin_bodega_resuelta_sigue_fallando():
    usuario = UserFactory(bodega=None)
    documento = DocumentoFactory(usuario=usuario)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="61350103",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    with patch(
        "ewoa.users.utils.bodega_operativa_en_tenant_para_usuario",
        return_value=None,
    ):
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            centro_costo_id_para_cuenta_desde_bodega_usuario(
                documento=documento,
                cuenta=cuenta,
                contexto="En FV TEST-1, la línea 1",
            )

    assert exc.value.code == "CTBEVT_028"
