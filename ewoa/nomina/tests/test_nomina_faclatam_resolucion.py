"""
Registro automático resolución nómina en FacLatam.
"""

from unittest.mock import patch

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.nomina.services.faclatam.constants import (
    CONFIG_NEL_PREFIJO,
    CONFIG_NEL_RESOLUCION_FACLATAM_STAMP,
    TYPE_DOC_NOMINA_AJUSTE,
    TYPE_DOC_NOMINA_INDIVIDUAL,
)
from ewoa.nomina.services.faclatam.resolucion_faclatam_service import (
    asegurar_resolucion_nomina_en_faclatam,
)


@pytest.mark.django_db
def test_encola_resolucion_9_y_10_y_guarda_stamp(company_id_nel, patch_empresa_nel):
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_NEL_RESOLUCION_FACLATAM_STAMP,
    ).delete()
    tipos = []

    endpoints = []

    def _fake_cola(**kwargs):
        endpoints.append(kwargs.get("endpoint", ""))
        payload = kwargs.get("payload") or {}
        if "type_document_id" in payload:
            tipos.append(payload["type_document_id"])
        return {"id": 1, "estado": "PENDIENTE", "sqs_message_id": "m"}

    with patch(
        "ewoa.nomina.services.faclatam.resolucion_faclatam_service."
        "FaclatamService.crear_peticion_y_enviar_a_cola",
        side_effect=_fake_cola,
    ):
        asegurar_resolucion_nomina_en_faclatam(
            company_id=company_id_nel,
            using_db="default",
        )
    assert tipos == [TYPE_DOC_NOMINA_INDIVIDUAL, TYPE_DOC_NOMINA_AJUSTE]
    assert endpoints[0] == "config/environment"
    stamp = ConfiguracionGeneral.get_text(
        CONFIG_NEL_RESOLUCION_FACLATAM_STAMP,
        default="",
        using_db="default",
    )
    assert "env" in stamp
    prefijo = (
        ConfiguracionGeneral.get_text(
            CONFIG_NEL_PREFIJO,
            default="NE",
            using_db="default",
        ).strip()
        or "NE"
    )
    assert prefijo in stamp


@pytest.mark.django_db
def test_no_reencola_si_mismo_stamp(company_id_nel, patch_empresa_nel):
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_NEL_RESOLUCION_FACLATAM_STAMP,
    ).delete()
    with patch(
        "ewoa.nomina.services.faclatam.resolucion_faclatam_service."
        "FaclatamService.crear_peticion_y_enviar_a_cola",
        return_value={"id": 1, "estado": "PENDIENTE", "sqs_message_id": "m"},
    ) as mock_cola:
        asegurar_resolucion_nomina_en_faclatam(
            company_id=company_id_nel,
            using_db="default",
        )
        assert mock_cola.call_count == 3
        asegurar_resolucion_nomina_en_faclatam(
            company_id=company_id_nel,
            using_db="default",
        )
        assert mock_cola.call_count == 3
