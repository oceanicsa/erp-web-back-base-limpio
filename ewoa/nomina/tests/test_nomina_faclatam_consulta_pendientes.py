"""
Tests reconsulta zipkey NEL.
"""

# pylint: disable=redefined-outer-name

from unittest.mock import patch

import pytest

from ewoa.nomina.models.nomina_electronica import (
    EstadoEnvioNelChoices,
    NominaElectronicaLog,
)
from ewoa.nomina.services.faclatam.consulta_pendientes_service import (
    LOG_PREFIJO_CONSULTA_ZIP,
    MAX_CONSULTAS_ZIP,
    encolar_consulta_zip_si_aplica,
)
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.faclatam.consulta_pendientes_service."
    "NominaFaclatamConsultaService.encolar_consulta_zipkey"
)
def test_encola_consulta_zip_hasta_max(
    mock_encolar, contrato_activo, patch_empresa_nel, company_id_nel
):
    mock_encolar.return_value = {"id": 1}
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(
        det,
        estado_envio=EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION,
        trackid="zip-1",
    )
    using_db = "default"
    for _ in range(MAX_CONSULTAS_ZIP):
        assert encolar_consulta_zip_si_aplica(
            doc, company_id=company_id_nel, using_db=using_db
        )
    assert (
        encolar_consulta_zip_si_aplica(
            doc, company_id=company_id_nel, using_db=using_db
        )
        is None
    )
    assert mock_encolar.call_count == MAX_CONSULTAS_ZIP
    assert (
        NominaElectronicaLog.objects.filter(
            nomina_electronica=doc,
            observaciones__startswith=LOG_PREFIJO_CONSULTA_ZIP,
        ).count()
        == MAX_CONSULTAS_ZIP
    )
