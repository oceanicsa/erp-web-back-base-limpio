"""Tests cupo correo documento PDF (tenant)."""

from unittest.mock import patch

import pytest

from ewoa.common.services.correo_documento_envio_cupo_service import (
    CupoCorreoDocumento,
    _cupo_desde_payload,
    validar_cupo_antes_envio_correo_documento,
)
from ewoa.inventory.errors.errores_documento import DocumentoEnvioCorreoError


def test_cupo_desde_payload_bloqueado():
    cupo = _cupo_desde_payload(
        {
            "correo_limite_envios_mensual": 5000,
            "consumo_periodo": 5000,
            "puede_enviar": False,
            "disponibles": 0,
        }
    )
    assert cupo.puede_enviar is False
    assert cupo.limite == 5000


@patch(
    "ewoa.common.services.correo_documento_envio_cupo_service."
    "obtener_cupo_correo_documento"
)
def test_validar_cupo_rechaza_cuando_supera_limite(mock_obtener):
    mock_obtener.return_value = CupoCorreoDocumento(
        limite=5000,
        consumo=4999,
        disponibles=1,
        puede_enviar=True,
    )
    with pytest.raises(DocumentoEnvioCorreoError):
        validar_cupo_antes_envio_correo_documento(
            empresa_id=1,
            using_db=None,
            cantidad_destinatarios=2,
        )


@patch(
    "ewoa.common.services.correo_documento_envio_cupo_service."
    "obtener_cupo_correo_documento"
)
def test_validar_cupo_permite_dentro_del_limite(mock_obtener):
    mock_obtener.return_value = CupoCorreoDocumento(
        limite=5000,
        consumo=100,
        disponibles=4900,
        puede_enviar=True,
    )
    validar_cupo_antes_envio_correo_documento(
        empresa_id=1,
        using_db=None,
        cantidad_destinatarios=1,
    )
