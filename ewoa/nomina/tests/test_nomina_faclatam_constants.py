"""
Tests constantes y endpoint envío NEL.
"""

from ewoa.nomina.models import TipoDocumentoNelChoices
from ewoa.nomina.services.faclatam.constants import (
    ENDPOINT_PAYROLL,
    ENDPOINT_PAYROLL_ADJUST_NOTE,
    NEL_ENDPOINTS_ENVIO,
    PERIODOS_MES_EWO_A_FACLATAM,
)
from ewoa.nomina.services.faclatam.envio_service import NominaFaclatamEnvioService


def test_endpoints_envio_incluyen_payroll():
    assert ENDPOINT_PAYROLL in NEL_ENDPOINTS_ENVIO
    assert ENDPOINT_PAYROLL_ADJUST_NOTE in NEL_ENDPOINTS_ENVIO


def test_periodos_mes_mapeo():
    assert PERIODOS_MES_EWO_A_FACLATAM[1] == "5"
    assert PERIODOS_MES_EWO_A_FACLATAM[2] == "4"


def test_endpoint_para_nota():
    class Doc:
        tipo_documento = TipoDocumentoNelChoices.NOTA_REEMPLAZO

    assert (
        NominaFaclatamEnvioService._endpoint_para(  # pylint: disable=protected-access
            Doc(), {}
        )
        == ENDPOINT_PAYROLL_ADJUST_NOTE
    )
