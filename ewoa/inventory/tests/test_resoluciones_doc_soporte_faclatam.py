"""Registro Faclatam de resoluciones documento soporte (TechnicalKey nil en DIAN)."""

from unittest.mock import MagicMock, patch

import pytest

from ewoa.inventory.constants.documento_electronico_constants import (
    DocumentoInfo,
    TYPE_DOCUMENT_IDS_REQUIEREN_TECHNICAL_KEY,
)
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.services.resoluciones_services import ResolucionesService

DIAN_DS_NIL_KEY = {
    "message": "Consulta generada con éxito",
    "ResponseDian": {
        "Envelope": {
            "Body": {
                "GetNumberingRangeResponse": {
                    "GetNumberingRangeResult": {
                        "ResponseList": {
                            "NumberRangeResponse": [
                                {
                                    "Prefix": "DS",
                                    "ResolutionNumber": "18764116507613",
                                    "TechnicalKey": {
                                        "_attributes": {"nil": "true"},
                                    },
                                }
                            ]
                        }
                    }
                }
            }
        }
    },
}


class TestDocumentoSoporteNumberingRange:
    def test_encontrar_item_con_technical_key_nil(self):
        item = FaclatamService.encontrar_item_resolucion_numbering_range(
            DIAN_DS_NIL_KEY,
            "18764116507613",
            "DS",
        )
        assert item is not None
        assert item["Prefix"] == "DS"

    def test_extraer_technical_key_nil_para_doc_soporte(self):
        assert (
            FaclatamService.extraer_technical_key_desde_respuesta_numbering_range(
                DIAN_DS_NIL_KEY,
                "18764116507613",
                "DS",
            )
            is None
        )

    def test_type_document_soporte_no_requiere_technical_key_en_constante(self):
        assert DocumentoInfo.ID_TIPO_DOC_SOPORTE not in (
            TYPE_DOCUMENT_IDS_REQUIEREN_TECHNICAL_KEY
        )


@pytest.mark.django_db
class TestCallbackNumberingDocSoporte:
    @patch("ewoa.inventory.services.faclatam_service.SQSClient")
    @patch.object(FaclatamService, "enviar_a_cola")
    def test_encola_config_resolution_sin_clave_tecnica(
        self, mock_enviar, _mock_sqs
    ):
        mock_enviar.return_value = {"sqs_message_id": "sqs-test"}

        peticion = MagicMock()
        peticion.company_id = 458
        peticion.payload = {
            "contexto_callback": {
                "type_document_id": DocumentoInfo.ID_TIPO_DOC_SOPORTE,
                "resolution": "18764116507613",
                "prefix": "DS",
                "tipo_documento_id": 10,
                "bodega_id": 1,
                "resolution_date": "2026-10-01",
                "from": 1,
                "to": 500,
            },
            "payload_enviado_cola": {
                "resolution_payload": {
                    "type_document_id": DocumentoInfo.ID_TIPO_DOC_SOPORTE,
                    "prefix": "DS",
                    "resolution": "18764116507613",
                    "resolution_date": "2026-10-01",
                    "from": 1,
                    "to": 500,
                    "date_from": "2026-10-01",
                    "date_to": "2028-10-01",
                }
            },
        }

        with patch(
            "ewoa.inventory.services.resoluciones_services.FaclatamPeticion"
        ) as mock_peticion_model:
            new_peticion = MagicMock()
            new_peticion.id = 999
            mock_peticion_model.objects.using.return_value.create.return_value = (
                new_peticion
            )

            ResolucionesService.encolar_config_resolution_desde_callback_numbering(
                "test_db",
                peticion,
                DIAN_DS_NIL_KEY,
            )

        mock_enviar.assert_called_once()
        call_kwargs = mock_enviar.call_args.kwargs
        assert "technical_key" not in call_kwargs["payload"]
