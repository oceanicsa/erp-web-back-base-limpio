"""Tests del servicio ConsultarFEL (software Oceanic)."""

from unittest.mock import MagicMock, patch

import pytest
from django.test import override_settings

from ewoa.core.services.consulta_fel_oceanic_service import (
    ConsultaFelOceanicError,
    consultar_software_facturacion_por_nit,
)


class TestConsultaFelOceanicService:
    @override_settings(
        ERP_UNNO_TOKEN="token-test",
        CONSULTAR_FEL_BASE_URLS=[
            "http://fel2.test",
            "http://fel3.test",
        ],
    )
    def test_exito_en_segundo_servidor(self):
        ok = MagicMock()
        ok.status_code = 200
        ok.json.return_value = {
            "success": True,
            "nit": "900123456",
            "software_id": "uuid-software",
            "pin": "12345",
            "mensaje": "ok",
        }
        miss = MagicMock()
        miss.status_code = 200
        miss.json.return_value = {
            "success": False,
            "mensaje": "No encontrado",
        }

        with patch(
            "ewoa.core.services.consulta_fel_oceanic_service.requests.get",
            side_effect=[miss, ok],
        ) as mock_get:
            data = consultar_software_facturacion_por_nit("900123456-7")

        assert data["software_id"] == "uuid-software"
        assert data["pin"] == "12345"
        assert data["consultarfel_base"] == "http://fel3.test"
        assert mock_get.call_count == 2

    @override_settings(
        ERP_UNNO_TOKEN="token-test",
        CONSULTAR_FEL_BASE_URLS=["http://fel2.test"],
    )
    def test_falla_si_ningun_servidor_responde_ok(self):
        miss = MagicMock()
        miss.status_code = 200
        miss.json.return_value = {"success": False, "mensaje": "No"}

        with patch(
            "ewoa.core.services.consulta_fel_oceanic_service.requests.get",
            return_value=miss,
        ):
            with pytest.raises(ConsultaFelOceanicError):
                consultar_software_facturacion_por_nit("900123456")
