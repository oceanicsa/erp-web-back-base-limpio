"""
Tests API nota eliminación NEL.
"""

# pylint: disable=redefined-outer-name

from unittest.mock import patch

import pytest

from ewoa.nomina.models.nomina_electronica import (
    EstadoEnvioNelChoices,
    NominaElectronica,
    TipoDocumentoNelChoices,
)
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.nomina_electronica_service.NominaFaclatamEnvioService."
    "encolar_documento"
)
def test_nota_eliminacion_202(
    mock_encolar, api_nomina, contrato_activo, patch_empresa_nel
):
    mock_encolar.return_value = {"id": 201, "estado": "PENDIENTE"}
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    soporte = crear_doc_nel(
        det,
        estado_envio=EstadoEnvioNelChoices.ENVIADO_OK,
        cune="CUNE-ELIM-1",
    )
    response = api_nomina.post(
        "/api/nomina/envio-electronico/nota-eliminacion/",
        {"nomina_electronica_id": soporte.id},
        format="json",
    )
    assert response.status_code == 202
    nota = NominaElectronica.objects.filter(
        tipo_documento=TipoDocumentoNelChoices.NOTA_ELIMINACION,
        referencia=soporte,
    ).first()
    assert nota is not None
    mock_encolar.assert_called_once()


@pytest.mark.django_db
def test_nota_eliminacion_rechazado_400(api_nomina, contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    soporte = crear_doc_nel(det, estado_envio=EstadoEnvioNelChoices.SIN_ENVIAR)
    response = api_nomina.post(
        "/api/nomina/envio-electronico/nota-eliminacion/",
        {"nomina_electronica_id": soporte.id},
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "NEL_008"
