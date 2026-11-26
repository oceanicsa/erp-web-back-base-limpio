"""
Semilla tipos comprobante NOM/PRV/PAR.
"""

from __future__ import annotations

import pytest

from ewoa.contabilidad.constants.nomina_contabilidad import BLOQUE_NOM
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.tipo_comprobante_nomina_seed_service import (
    CODIGO_TIPO_NOM,
    asegurar_tipos_comprobante_nomina,
    tipo_comprobante_activo_por_bloque,
)


@pytest.mark.django_db
def test_asegurar_crea_tres_codigos():
    asegurar_tipos_comprobante_nomina()
    for codigo in ("NOM", "PRV", "PAR"):
        assert TipoComprobante.objects.filter(codigo=codigo, activo=True).exists()


@pytest.mark.django_db
def test_asegurar_idempotente():
    asegurar_tipos_comprobante_nomina()
    asegurar_tipos_comprobante_nomina()
    assert TipoComprobante.objects.filter(codigo=CODIGO_TIPO_NOM).count() == 1


@pytest.mark.django_db
def test_tipo_por_bloque_nom_clase_devengos():
    asegurar_tipos_comprobante_nomina()
    tipo = tipo_comprobante_activo_por_bloque(BLOQUE_NOM)
    assert tipo is not None
    assert tipo.codigo == CODIGO_TIPO_NOM
    assert tipo.clase_documento == ClaseDocumentoComprobanteChoices.NOMINA_DEVENGOS
