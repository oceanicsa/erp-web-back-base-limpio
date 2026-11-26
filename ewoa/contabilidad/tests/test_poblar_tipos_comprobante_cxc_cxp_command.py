"""Pruebas — management command poblar_tipos_comprobante_cxc_cxp."""

from __future__ import annotations

import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.tipo_comprobante_cxc_cxp_seed_service import (
    CODIGO_CE_CXP,
    CODIGO_RC_CXC,
)


@pytest.mark.django_db
def test_poblar_tipos_comprobante_cxc_cxp_command():
    call_command("poblar_tipos_comprobante_cxc_cxp", verbosity=0)

    rc = TipoComprobante.objects.get(codigo=CODIGO_RC_CXC)
    ce = TipoComprobante.objects.get(codigo=CODIGO_CE_CXP)
    assert rc.cxc_recibo_de_caja is True
    assert rc.pos_recibo_egreso is False
    assert ce.cxp_comprobante_de_egreso is True
    assert ce.pos_recibo_egreso is False
