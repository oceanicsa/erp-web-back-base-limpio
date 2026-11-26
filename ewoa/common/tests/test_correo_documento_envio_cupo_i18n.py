"""i18n errores cupo correo documento."""

from django.utils import translation

from ewoa.common.services.correo_documento_envio_cupo_service import (
    validar_cupo_antes_envio_correo_documento,
)
from ewoa.inventory.errors.errores_documento import DocumentoEnvioCorreoError
from unittest.mock import patch

import pytest

from ewoa.common.services.correo_documento_envio_cupo_service import CupoCorreoDocumento


@patch(
    "ewoa.common.services.correo_documento_envio_cupo_service."
    "obtener_cupo_correo_documento"
)
def test_mensaje_limite_correo_en_ingles(mock_obtener):
    mock_obtener.return_value = CupoCorreoDocumento(
        limite=5000,
        consumo=5000,
        disponibles=0,
        puede_enviar=False,
    )
    with translation.override("en"):
        with pytest.raises(DocumentoEnvioCorreoError) as exc_info:
            validar_cupo_antes_envio_correo_documento(
                empresa_id=1,
                using_db=None,
                cantidad_destinatarios=1,
            )
    err = exc_info.value.detail["errors"][0]
    assert "monthly email sending limit" in err["message"].lower()
