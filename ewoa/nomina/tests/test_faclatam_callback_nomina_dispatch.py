"""
Dispatcher FacLatam: rama sin document_id debe procesar NEL.
"""

# pylint: disable=protected-access

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from ewoa.inventory.models.faclatam import FaclatamPeticion
from ewoa.inventory.views.faclatam_nomina_callback import (
    procesar_nel_callback_si_aplica,
)


@pytest.mark.django_db
def test_callback_sin_document_id_delega_nel():
    from ewoa.inventory.views import faclatam as faclatam_views

    peticion = MagicMock(spec=FaclatamPeticion)
    peticion.endpoint = "payroll"
    peticion.payload = {}

    resp_data = {"message": "ok"}
    final = {"x": 1}

    mock_nel = MagicMock(return_value=(None, final))
    with patch(
        "ewoa.inventory.views.faclatam_nomina_callback.procesar_nel_callback_si_aplica",
        mock_nel,
    ):
        out = faclatam_views._callback_exito_rama_sin_document_id(
            MagicMock(),
            db_name="default",
            peticion=peticion,
            response_data=resp_data,
            sqs_message_id="mid",
            company_id=1,
            endpoint="payroll",
            respuesta_final=final,
        )
    assert out == (None, final)
    mock_nel.assert_called_once()
    call_kw = mock_nel.call_args.kwargs
    assert call_kw["db_name"] == "default"
    assert call_kw["peticion"] is peticion
    assert call_kw["response_data"] is resp_data
    assert call_kw["respuesta_final"] is final


@pytest.mark.django_db
def test_callback_sin_document_id_sin_contexto_sigue_resolucion():
    from ewoa.inventory.views import faclatam as faclatam_views

    peticion = MagicMock(spec=FaclatamPeticion)
    peticion.endpoint = "invoice"
    peticion.payload = {}

    out = faclatam_views._callback_exito_rama_sin_document_id(
        MagicMock(),
        db_name="default",
        peticion=peticion,
        response_data={},
        sqs_message_id="mid",
        company_id=1,
        endpoint="invoice",
        respuesta_final={},
    )
    assert out == (None, {})


@pytest.mark.django_db
def test_callback_nel_sin_meta_id_devuelve_400():
    peticion = MagicMock(spec=FaclatamPeticion)
    peticion.endpoint = "payroll"
    peticion.payload = {}
    final = {"x": 1}
    resp, out = procesar_nel_callback_si_aplica(
        db_name="default",
        peticion=peticion,
        response_data={},
        respuesta_final=final,
    )
    assert resp is not None
    assert resp.status_code == 400
    assert out is final
