"""
Operador crediticio predeterminado al preparar creación de documento.
"""

import pytest

from ewoa.common.models.tercero import TerceroOperadorCrediticio
from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import TipoDocumentoFactory

pytestmark = pytest.mark.django_db


def test_asignar_operador_crediticio_predeterminado_sin_valores_tipo():
    tercero = TerceroFactory()
    TerceroOperadorCrediticio.objects.create(
        tercero=tercero,
        es_operador_crediticio=True,
        es_operador_crediticio_predeterminado=True,
    )
    tipo = TipoDocumentoFactory(
        cab_req_operador_crediticio=(
            TipoDocumentoConstants.CAB_REQ_OPERADOR_CREDITICIO_OPCIONAL
        ),
    )
    data: dict = {}
    DocumentoService._asignar_valores_predeterminados(data, tipo)
    assert data["operador_crediticio"] == tercero.id


def test_no_asignar_operador_si_tipo_no_lo_requiere():
    tercero = TerceroFactory()
    TerceroOperadorCrediticio.objects.create(
        tercero=tercero,
        es_operador_crediticio=True,
        es_operador_crediticio_predeterminado=True,
    )
    tipo = TipoDocumentoFactory(
        cab_req_operador_crediticio=(
            TipoDocumentoConstants.CAB_REQ_OPERADOR_CREDITICIO_NO
        ),
    )
    data: dict = {}
    DocumentoService._asignar_valores_predeterminados(data, tipo)
    assert "operador_crediticio" not in data
