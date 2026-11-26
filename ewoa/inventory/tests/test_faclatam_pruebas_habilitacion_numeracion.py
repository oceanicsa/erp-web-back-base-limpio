"""Numeración consecutiva en cadena de facturas de pruebas de habilitación."""

from unittest.mock import patch

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_HABILITACION_FACTURA_INICIAL,
)
from ewoa.inventory.services.faclatam_service import (
    TIPO_EVENTO_PRUEBAS_HABILITACION_FACTURA_SIGUIENTE,
    construir_payload_pruebas_habilitacion_invoice,
    encolar_siguiente_factura_pruebas_habilitacion,
)


@pytest.mark.django_db
def test_primera_factura_no_incrementa_contador_hasta_siguiente_exito():
    """Tras encolar la 1.ª, el contador no debe avanzar (solo tras OK en callback)."""
    company_id = 1
    inicio = 990000400
    with patch(
        "ewoa.inventory.services.faclatam_service.get_company_db_name",
        return_value="default",
    ):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_HABILITACION_FACTURA_INICIAL,
            defaults={"valor_numero": inicio},
        )
        payload = construir_payload_pruebas_habilitacion_invoice(company_id)
        assert payload["number"] == inicio
        row = ConfiguracionGeneral.objects.get(
            configuracion=CONFIG_HABILITACION_FACTURA_INICIAL
        )
        assert row.valor_numero == inicio


@pytest.mark.django_db
def test_siguiente_factura_tras_exito_usa_numero_consecutivo():
    company_id = 1
    inicio = 990000327
    with patch(
        "ewoa.inventory.services.faclatam_service.get_company_db_name",
        return_value="default",
    ):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion=CONFIG_HABILITACION_FACTURA_INICIAL,
            defaults={"valor_numero": inicio},
        )
        with patch(
            "ewoa.inventory.services.faclatam_service.FaclatamService"
        ) as mock_svc:
            mock_svc.return_value.crear_peticion_y_enviar_a_cola.return_value = {
                "id": 1,
            }
            encolar_siguiente_factura_pruebas_habilitacion(
                company_id,
                {
                    "tipo": TIPO_EVENTO_PRUEBAS_HABILITACION_FACTURA_SIGUIENTE,
                    "endpoint": "invoice/set-uuid",
                },
                None,
            )
            kwargs = mock_svc.return_value.crear_peticion_y_enviar_a_cola.call_args.kwargs
            assert kwargs["payload"]["number"] == inicio + 1

        row = ConfiguracionGeneral.objects.get(
            configuracion=CONFIG_HABILITACION_FACTURA_INICIAL
        )
        assert row.valor_numero == inicio + 1
