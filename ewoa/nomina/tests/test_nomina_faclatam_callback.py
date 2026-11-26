"""
Tests callback NEL.
"""

# pylint: disable=redefined-outer-name

from unittest.mock import patch

import pytest

from ewoa.inventory.models.faclatam import FaclatamPeticion, FaclatamPeticionEstado
from ewoa.nomina.models.nomina_electronica import EstadoEnvioNelChoices
from ewoa.nomina.services.faclatam.callback_service import (
    es_peticion_nomina_electronica,
    procesar_callback_nomina_electronica,
)
from ewoa.nomina.services.faclatam.constants import NEL_PAYLOAD_META_ID
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


def test_es_peticion_por_endpoint_payroll():
    p = FaclatamPeticion(endpoint="payroll", payload={})
    assert es_peticion_nomina_electronica(p) is True


def test_es_peticion_por_meta_id():
    p = FaclatamPeticion(endpoint="x", payload={NEL_PAYLOAD_META_ID: 1})
    assert es_peticion_nomina_electronica(p) is True


def test_no_es_peticion_factura():
    p = FaclatamPeticion(endpoint="invoice", payload={"type_document_id": 1})
    assert es_peticion_nomina_electronica(p) is False


@pytest.mark.django_db
def test_callback_autorizado_actualiza_doc(contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    peticion = FaclatamPeticion.objects.create(
        company_id=1,
        endpoint="payroll",
        payload={NEL_PAYLOAD_META_ID: doc.id, "prefix": "NE"},
    )
    response = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendNominaSyncResponse": {
                        "SendNominaSyncResult": {
                            "IsValid": "true",
                            "StatusMessage": "OK",
                        }
                    }
                }
            }
        },
    }
    procesar_callback_nomina_electronica(
        db_name="default",
        peticion=peticion,
        response_data=response,
        respuesta_final={},
    )
    doc.refresh_from_db()
    peticion.refresh_from_db()
    assert doc.estado_envio == EstadoEnvioNelChoices.ENVIADO_OK
    assert peticion.estado == FaclatamPeticionEstado.COMPLETADO


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.faclatam.consulta_pendientes_service."
    "encolar_seguimiento_dian_tras_callback"
)
def test_callback_procesado_anteriormente_pendiente_cune(
    mock_seguimiento, contrato_activo, patch_empresa_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    cune = "a" * 96
    peticion = FaclatamPeticion.objects.create(
        company_id=1,
        endpoint="payroll",
        payload={NEL_PAYLOAD_META_ID: doc.id},
    )
    response = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendNominaSyncResponse": {
                        "SendNominaSyncResult": {
                            "IsValid": "false",
                            "StatusDescription": f"CUNE {cune}",
                            "ErrorMessage": {
                                "string": (
                                    "Regla: 90, Rechazo: Documento procesado "
                                    "anteriormente."
                                )
                            },
                        }
                    }
                }
            }
        },
    }
    procesar_callback_nomina_electronica(
        db_name="default",
        peticion=peticion,
        response_data=response,
        respuesta_final={},
    )
    doc.refresh_from_db()
    peticion.refresh_from_db()
    assert doc.estado_envio == EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION
    assert doc.cune == cune
    assert peticion.estado == FaclatamPeticionEstado.COMPLETADO
    mock_seguimiento.assert_called_once()


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.faclatam.consulta_pendientes_service."
    "encolar_seguimiento_dian_tras_callback"
)
def test_callback_zipkey_pendiente(mock_seguimiento, contrato_activo):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    peticion = FaclatamPeticion.objects.create(
        company_id=1,
        endpoint="payroll",
        payload={NEL_PAYLOAD_META_ID: doc.id},
    )
    response = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendTestSetAsyncResponse": {
                        "SendTestSetAsyncResult": {"ZipKey": "zip-123"}
                    }
                }
            }
        },
    }
    procesar_callback_nomina_electronica(
        db_name="default",
        peticion=peticion,
        response_data=response,
        respuesta_final={},
    )
    doc.refresh_from_db()
    assert doc.estado_envio == EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION
    assert doc.trackid == "zip-123"
