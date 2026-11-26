"""Tests semilla RC/CE CxC/CxP."""

import pytest

from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.tipo_comprobante_cxc_cxp_seed_service import (
    asegurar_tipos_comprobante_cxc_cxp,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory

pytestmark = pytest.mark.django_db


def test_asegurar_crea_rc_y_ce():
    asegurar_tipos_comprobante_cxc_cxp()

    rc = TipoComprobante.objects.get(codigo="RC")
    assert rc.cxc_recibo_de_caja is True
    assert rc.clase_documento == ClaseDocumentoComprobanteChoices.NOTA_CONTABLE

    ce = TipoComprobante.objects.get(codigo="CE")
    assert ce.cxp_comprobante_de_egreso is True


def test_asegurar_idempotente_y_preserva_pg2_si_rc_era_caja_menor():
    TipoComprobanteFactory(
        codigo="RC",
        descripcion="Reembolsos Caja Menor",
        clase_documento=ClaseDocumentoComprobanteChoices.REEMBOLSOS_CAJA_MENOR,
        cxc_recibo_de_caja=False,
    )

    asegurar_tipos_comprobante_cxc_cxp()
    asegurar_tipos_comprobante_cxc_cxp()

    assert TipoComprobante.objects.filter(codigo="PG2").exists()
    rc = TipoComprobante.objects.get(codigo="RC")
    assert rc.cxc_recibo_de_caja is True
    assert TipoComprobante.objects.filter(cxc_recibo_de_caja=True).count() == 1
    assert TipoComprobante.objects.filter(cxp_comprobante_de_egreso=True).count() == 1
