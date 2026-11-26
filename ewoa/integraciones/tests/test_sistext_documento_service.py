"""
Tests mapeo sistext.
"""

from __future__ import annotations

import pytest

from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.services.sistext_documento_service import (
    SistextDocumentoService,
)


def test_documento_externo_ref_indice_cero_sin_sufijo():
    ref = SistextDocumentoService.documento_externo_ref("cid", "llave", 0)
    assert ref == "SISTEXT-cid-llave"


def test_documento_externo_ref_con_indice():
    ref = SistextDocumentoService.documento_externo_ref("cid", "llave", 2)
    assert ref.endswith("-2")


@pytest.mark.django_db
def test_aplicar_mensaje_rechaza_sin_items():
    from ewoa.core.tests.factories import SuscriptorEmpresaFactory
    from ewoa.integraciones.services.cliente_service import IntegracionClienteService

    empresa = SuscriptorEmpresaFactory()
    creado = IntegracionClienteService.crear(
        empresa_id=empresa.id,
        nombre="x",
        scopes="documentos.crear",
    )
    with pytest.raises(IntegracionNegocioError):
        SistextDocumentoService.aplicar_mensaje(
            cliente=creado["cliente"],
            llave_idempotencia="k1",
            documentos=[
                {"tipo_documento": "fv", "numero": 1, "fecha": "2025-01-01"},
            ],
        )
