"""
Fixtures compartidas — tests importación saldos contables.
"""

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory


@pytest.fixture
def usuario_import_saldos(db):
    user = UserFactory()
    perm_doc = Permission.objects.get(codename="add_documentoct")
    perm_puc = Permission.objects.get(codename="add_plandecuentas")
    user.user_permissions.add(perm_doc, perm_puc)
    return user


@pytest.fixture
def setup_import_saldos(db):
    periodo = PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, prefijo="B01")
    tipo = TipoComprobanteFactory(
        codigo="SI",
        descripcion="Saldos Iniciales",
        clase_documento=ClaseDocumentoComprobanteChoices.SALDOS_INICIALES,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo, bodega=bodega, consecutivo=1
    )
    cuenta_debito = PlanDeCuentasFactory(
        cuenta_contable="11050501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_credito = PlanDeCuentasFactory(
        cuenta_contable="31050501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    return {
        "periodo": periodo,
        "bodega": bodega,
        "tipo": tipo,
        "cuenta_debito": cuenta_debito,
        "cuenta_credito": cuenta_credito,
    }
