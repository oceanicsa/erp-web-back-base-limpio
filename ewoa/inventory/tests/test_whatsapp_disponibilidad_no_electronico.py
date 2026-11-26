"""Disponibilidad WhatsApp — documentos no electrónicos."""

from unittest.mock import MagicMock, patch

import pytest

from ewoa.inventory.services.whatsapp_cupo_service import CupoWhatsapp
from ewoa.inventory.services.whatsapp_envio_service import (
    WhatsappEnvioService,
    _documento_es_electronico,
)


def test_documento_es_electronico_usa_tipo():
    doc = MagicMock()
    doc.es_documento_electronico = MagicMock(return_value=False)
    assert _documento_es_electronico(doc) is False


@patch(
    "ewoa.inventory.services.whatsapp_envio_service.obtener_cupo_whatsapp",
)
@patch(
    "ewoa.inventory.services.whatsapp_envio_service.listar_telefonos_tercero",
    return_value=["+573001234567"],
)
@patch(
    "ewoa.inventory.services.whatsapp_envio_service._documento_es_electronico",
    return_value=False,
)
@patch(
    "ewoa.inventory.services.whatsapp_envio_service._whatsapp_ya_enviado_exitoso",
    return_value=False,
)
@patch(
    "ewoa.inventory.services.whatsapp_envio_service.DocumentoElectronico"
)
@patch(
    "ewoa.inventory.services.whatsapp_envio_service.DocumentoService.validate_permissions"
)
@patch.object(WhatsappEnvioService, "_db_alias", return_value="default")
def test_disponibilidad_no_electronico_sin_dian_puede_enviar(
    _db,
    _perm,
    mock_doc_elec_model,
    _ya_enviado,
    _es_elec,
    _tel,
    mock_cupo,
):
    mock_cupo.return_value = CupoWhatsapp(
        activo=True,
        limite=None,
        consumo=0,
        disponibles=None,
        puede_enviar=True,
    )
    mock_doc_elec_model.objects.using.return_value.filter.return_value.order_by.return_value.first.return_value = None

    user = MagicMock()
    user.empresa = MagicMock(id=1)
    doc = MagicMock()
    doc.id = 10
    doc.tercero_id = 5
    doc.tipo_de_documento = MagicMock()

    with patch(
        "ewoa.inventory.services.whatsapp_envio_service.Documento"
    ) as mock_documento:
        mock_documento.objects.using.return_value.select_related.return_value.get.return_value = doc
        payload = WhatsappEnvioService.obtener_disponibilidad(user, 10)

    data = payload["data"]
    assert data["documento_electronico"] is False
    assert data["requiere_envio_dian"] is False
    assert data["enviado_dian"] is False
    assert data["puede_enviar"] is True
