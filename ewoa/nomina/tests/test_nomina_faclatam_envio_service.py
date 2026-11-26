"""
Tests envio_service NEL.
"""

# pylint: disable=redefined-outer-name

from unittest.mock import patch

import pytest

from ewoa.inventory.models.faclatam import FaclatamPeticion, FaclatamPeticionEstado
from ewoa.nomina.models.nomina_electronica import (
    EstadoEnvioNelChoices,
    NominaElectronicaLog,
)
from ewoa.nomina.services.faclatam.envio_service import NominaFaclatamEnvioService
from ewoa.nomina.services.faclatam.resolucion_faclatam_service import (
    _guardar_stamp,
    _prefijo_nomina,
    _rango_consecutivos_nomina,
    _stamp_resolucion,
)
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
def test_materializar_un_empleado(contrato_activo, patch_empresa_nel, company_id_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    crear_detalle_con_conceptos(enc, contrato.empleado)
    svc = NominaFaclatamEnvioService(company_id=company_id_nel)
    docs = svc.materializar_desde_encabezados([enc.id])
    assert len(docs) == 1
    assert docs[0].estado_envio == EstadoEnvioNelChoices.SIN_ENVIAR
    assert docs[0].prefijo == "NE"


@pytest.mark.django_db
def test_materializar_no_duplica_si_ya_pendiente(
    contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    crear_doc_nel(
        det,
        estado_envio=EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION,
    )
    svc = NominaFaclatamEnvioService(company_id=company_id_nel)
    docs = svc.materializar_desde_encabezados([enc.id])
    assert not docs


@pytest.mark.django_db
def test_materializar_permite_nuevo_tras_rechazo(
    contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    crear_doc_nel(det, estado_envio=EstadoEnvioNelChoices.ENVIADO_ERROR, numero=1)
    svc = NominaFaclatamEnvioService(company_id=company_id_nel)
    docs = svc.materializar_desde_encabezados([enc.id])
    assert len(docs) == 1
    assert docs[0].numero == 2


@pytest.mark.django_db
@patch(
    "ewoa.nomina.services.faclatam.envio_service.FaclatamService."
    "crear_peticion_y_enviar_a_cola"
)
def test_encolar_documento(
    mock_cola, contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    peticion = FaclatamPeticion.objects.create(
        company_id=company_id_nel,
        estado=FaclatamPeticionEstado.PENDIENTE,
        payload={},
        endpoint="payroll",
    )
    mock_cola.return_value = {
        "id": peticion.id,
        "estado": "PENDIENTE",
        "sqs_message_id": "msg-1",
    }
    using_db = "default"
    _guardar_stamp(
        _stamp_resolucion(
            _prefijo_nomina(using_db),
            *_rango_consecutivos_nomina(using_db),
        ),
        using_db=using_db,
    )
    svc = NominaFaclatamEnvioService(company_id=company_id_nel)
    result = svc.encolar_documento(doc)
    doc.refresh_from_db()
    assert result["id"] == peticion.id
    assert doc.faclatam_peticion_id == peticion.id
    assert doc.estado_envio == EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION
    assert doc.inc_folio_id is not None
    assert NominaElectronicaLog.objects.filter(nomina_electronica=doc).exists()
    mock_cola.assert_called_once()
    assert mock_cola.call_args.kwargs["endpoint"] == "payroll"


@pytest.mark.django_db
def test_enviar_lote_registra_error_armado(
    contrato_activo, patch_empresa_nel, company_id_nel
):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    contrato.medio_pago = None
    contrato.save(update_fields=["medio_pago"])
    svc = NominaFaclatamEnvioService(company_id=company_id_nel)
    ok, fail = svc.enviar_lote(doc.proceso_uuid)
    assert ok == 0
    assert fail == 1
    doc.refresh_from_db()
    assert doc.estado_envio == EstadoEnvioNelChoices.ENVIADO_ERROR
