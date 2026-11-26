"""
Tests NominaElectronicaService.
"""

# pylint: disable=redefined-outer-name

from datetime import date

import pytest

from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.models import EstadoNominaChoices, NominaEncabezado
from ewoa.nomina.models.nomina_electronica import EstadoEnvioNelChoices
from ewoa.nomina.services.nomina_electronica_service import NominaElectronicaService
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.nel_faclatam_fixtures import (
    crear_detalle_con_conceptos,
    crear_doc_nel,
    crear_encabezado_liquidado,
    preparar_contrato_nel,
)


@pytest.mark.django_db
def test_preview_excluye_borrador(contrato_activo):
    tipo = TipoNominaFactory()
    NominaEncabezado.objects.create(
        tipo_nomina=tipo,
        nombre="Borrador",
        fecha_inicio=date(2026, 5, 1),
        fecha_fin=date(2026, 5, 31),
        estado=EstadoNominaChoices.BORRADOR,
    )
    data = NominaElectronicaService.preview_periodo(mes=5, anio=2026)
    assert data["encabezados"][0]["incluir_en_envio"] is False


@pytest.mark.django_db
def test_preview_aceptada_cuando_todos_docs_ok(contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato, anio=2026, mes=6)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    doc.estado_envio = EstadoEnvioNelChoices.ENVIADO_OK
    doc.save(update_fields=["estado_envio"])
    data = NominaElectronicaService.preview_periodo(mes=6, anio=2026)
    assert data["encabezados"][0]["estado_dian"] == "aceptada"


@pytest.mark.django_db
def test_enviar_periodo_sin_liquidadas_lanza_nel_001():
    with pytest.raises(NominaError) as exc:
        NominaElectronicaService.enviar_periodo(
            company_id=1,
            mes=1,
            anio=2090,
            encabezado_ids=None,
            user=None,
        )
    assert exc.value.detail["errors"][0]["code"] == "NEL_001"


@pytest.mark.django_db
def test_reintentar_solo_rechazada(contrato_activo, patch_empresa_nel, company_id_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    doc.estado_envio = EstadoEnvioNelChoices.ENVIADO_OK
    doc.save(update_fields=["estado_envio"])
    with pytest.raises(NominaError) as exc:
        NominaElectronicaService.reintentar_documento(
            company_id=company_id_nel,
            nomina_electronica_id=doc.id,
            user=None,
        )
    assert exc.value.detail["errors"][0]["code"] == "NEL_003"


@pytest.mark.django_db
def test_consultar_dian_sin_trackid_nel_004(
    contrato_activo, company_id_nel, monkeypatch
):
    monkeypatch.setattr(
        "ewoa.nomina.services.nomina_electronica_service.get_company_db_name",
        lambda _cid: "default",
    )
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det)
    with pytest.raises(NominaError) as exc:
        NominaElectronicaService.consultar_dian(
            company_id=company_id_nel,
            nomina_electronica_id=doc.id,
        )
    assert exc.value.detail["errors"][0]["code"] == "NEL_004"


@pytest.mark.django_db
def test_listar_documentos_periodo(contrato_activo, patch_empresa_nel):
    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato, anio=2027, mes=12)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    crear_doc_nel(det, numero=3, consecutivo="NE3")
    items = NominaElectronicaService.listar_documentos_periodo(mes=12, anio=2027)
    assert len(items) == 1
    assert items[0]["numero"] == 3
