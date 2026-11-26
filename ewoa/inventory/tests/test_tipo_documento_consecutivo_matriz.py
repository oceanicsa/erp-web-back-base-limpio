"""
Matriz tipo documento × bodega en consecutivos de inventario.
"""

import pytest

from ewoa.inventory.models.tipo_documento import TipoDocumentoConsecutivo
from ewoa.inventory.services.tipo_documento_consecutivo_services import (
    TipoDocumentoConsecutivoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    TipoDocumentoConsecutivoFactory,
    TipoDocumentoFactory,
)


@pytest.mark.django_db
def test_asegurar_matriz_crea_faltantes_con_consecutivo_cero():
    tipo_a = TipoDocumentoFactory(activo=True)
    tipo_b = TipoDocumentoFactory(activo=True)
    bodega = BodegaFactory(activo=True)
    TipoDocumentoConsecutivoFactory(tipo_documento=tipo_a, bodega=bodega, consecutivo=5)

    assert not TipoDocumentoConsecutivo.objects.filter(
        tipo_documento=tipo_b, bodega=bodega
    ).exists()

    creados = TipoDocumentoConsecutivoService.asegurar_matriz_consecutivos_faltantes()

    assert creados >= 1
    assert TipoDocumentoConsecutivo.objects.filter(
        tipo_documento=tipo_b, bodega=bodega, consecutivo=0
    ).exists()
    assert (
        TipoDocumentoConsecutivo.objects.get(
            tipo_documento=tipo_a, bodega=bodega
        ).consecutivo
        == 5
    )
