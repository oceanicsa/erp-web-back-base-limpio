"""
Tests API envío electrónico nómina.
"""

# pylint: disable=redefined-outer-name

from datetime import date
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from ewoa.nomina.models import EstadoNominaChoices, NominaEncabezado
from ewoa.nomina.models.nomina_electronica import EstadoEnvioNelChoices
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
def test_preview_envio_electronico_vacio(api_nomina):
    response = api_nomina.get(
        "/api/nomina/envio-electronico/preview/",
        {"mes": 12, "anio": 2099},
    )
    assert response.status_code == 200
    assert response.data["resumen"]["total_encabezados"] == 0


@pytest.mark.django_db
def test_preview_query_invalida(api_nomina):
    response = api_nomina.get(
        "/api/nomina/envio-electronico/preview/",
        {"mes": 13, "anio": 2027},
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_preview_con_encabezado_liquidado(api_nomina):
    tipo = TipoNominaFactory()
    NominaEncabezado.objects.create(
        tipo_nomina=tipo,
        nombre="Dic 2098",
        fecha_inicio=date(2098, 12, 1),
        fecha_fin=date(2098, 12, 31),
        estado=EstadoNominaChoices.LIQUIDADA,
    )
    response = api_nomina.get(
        "/api/nomina/envio-electronico/preview/",
        {"mes": 12, "anio": 2098},
    )
    assert response.status_code == 200
    assert response.data["resumen"]["total_encabezados"] == 1


@pytest.mark.django_db
def test_enviar_sin_liquidadas_400(api_nomina):
    response = api_nomina.post(
        "/api/nomina/envio-electronico/enviar/",
        {"mes": 1, "anio": 2090},
        format="json",
    )
    assert response.status_code == 400
    payload = response.data
    if isinstance(payload.get("detail"), dict):
        payload = payload["detail"]
    assert payload["errors"][0]["code"] == "NEL_001"


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.nomina_electronica_service.NominaFaclatamEnvioService."
    "encolar_documento"
)
def test_enviar_202(mock_encolar, api_nomina, contrato_activo, patch_empresa_nel):
    mock_encolar.return_value = {"id": 99, "estado": "PENDIENTE"}
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato, anio=2027, mes=11)
    crear_detalle_con_conceptos(enc, contrato.empleado)
    response = api_nomina.post(
        "/api/nomina/envio-electronico/enviar/",
        {"mes": 11, "anio": 2027},
        format="json",
    )
    assert response.status_code == 202
    assert response.data["encolados_ok"] == 1
    assert mock_encolar.called


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.nomina_electronica_service.NominaFaclatamEnvioService."
    "encolar_documento"
)
def test_enviar_con_docs_ya_materializados(
    mock_encolar, api_nomina, contrato_activo, patch_empresa_nel
):
    mock_encolar.return_value = {"id": 99, "estado": "PENDIENTE"}
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato, anio=2027, mes=11)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    crear_doc_nel(det, numero=10, consecutivo="NE10")
    response = api_nomina.post(
        "/api/nomina/envio-electronico/enviar/",
        {"mes": 11, "anio": 2027},
        format="json",
    )
    assert response.status_code == 202
    assert response.data["encolados_ok"] == 1
    assert mock_encolar.called


@pytest.mark.django_db
def test_documentos_list(api_nomina, contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato, anio=2027, mes=10)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    crear_doc_nel(det)
    response = api_nomina.get(
        "/api/nomina/envio-electronico/documentos/",
        {"mes": 10, "anio": 2027},
    )
    assert response.status_code == 200
    assert len(response.data["documentos"]) == 1
    assert response.data["documentos"][0]["tipo_documento"] == 0


@pytest.mark.django_db
def test_preview_payload(api_nomina, contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    response = api_nomina.get(
        "/api/nomina/envio-electronico/preview-payload/",
        {"nomina_electronica_id": doc.id},
    )
    assert response.status_code == 200
    assert "payload" in response.data
    assert response.data["payload"]["type_document_id"] == 9


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.nomina_electronica_service.NominaFaclatamEnvioService."
    "encolar_documento"
)
def test_reintentar_202(mock_encolar, api_nomina, contrato_activo, patch_empresa_nel):
    mock_encolar.return_value = {"id": 100}
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det, estado_envio=EstadoEnvioNelChoices.ENVIADO_ERROR)
    response = api_nomina.post(
        "/api/nomina/envio-electronico/reintentar/",
        {"nomina_electronica_id": doc.id},
        format="json",
    )
    assert response.status_code == 202


@pytest.mark.django_db
def test_reintentar_aceptada_400(api_nomina, contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det, estado_envio=EstadoEnvioNelChoices.ENVIADO_OK)
    response = api_nomina.post(
        "/api/nomina/envio-electronico/reintentar/",
        {"nomina_electronica_id": doc.id},
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_consultar_dian_sin_trackid_400(api_nomina, contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    response = api_nomina.post(
        "/api/nomina/envio-electronico/consultar-dian/",
        {"nomina_electronica_id": doc.id},
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_sin_permiso_liquidar_403(nomina_user):
    client = APIClient()
    client.force_authenticate(user=nomina_user)
    response = client.get(
        "/api/nomina/envio-electronico/preview/",
        {"mes": 1, "anio": 2026},
    )
    assert response.status_code == 403
