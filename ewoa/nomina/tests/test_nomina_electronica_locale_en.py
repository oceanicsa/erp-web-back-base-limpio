"""
I18n errores API envío electrónico nómina (NEL).
"""

# pylint: disable=redefined-outer-name

import pytest
from django.utils import translation

from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.services.nomina_electronica_service import NominaElectronicaService


@pytest.mark.django_db
def test_nel_001_traducido_en():
    with translation.override("en"):
        with pytest.raises(NominaError) as exc:
            NominaElectronicaService.enviar_periodo(
                company_id=1,
                mes=1,
                anio=2099,
                encabezado_ids=None,
                user=None,
            )
        err = exc.value.detail["errors"][0]
        assert err["code"] == "NEL_001"
        assert err["message"] == (
            "There are no payroll runs liquidated in the period to send"
        )
        assert "Liquidate" in err["solution"]


@pytest.mark.django_db
def test_nel_003_traducido_en(contrato_activo, patch_empresa_nel, company_id_nel):
    from ewoa.nomina.tests.nel_faclatam_fixtures import (
        crear_detalle_con_conceptos,
        crear_doc_nel,
        crear_encabezado_liquidado,
        preparar_contrato_nel,
    )

    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det, estado_envio=1)

    with translation.override("en"):
        with pytest.raises(NominaError) as exc:
            NominaElectronicaService.reintentar_documento(
                company_id=company_id_nel,
                nomina_electronica_id=doc.id,
                user=None,
            )
        err = exc.value.detail["errors"][0]
        assert err["code"] == "NEL_003"
        assert err["message"] == ("You can only retry a rejected or unsent submission")


@pytest.mark.django_db
def test_nel_004_traducido_en(contrato_activo, patch_empresa_nel, company_id_nel):
    from ewoa.nomina.models.nomina_electronica import EstadoEnvioNelChoices
    from ewoa.nomina.tests.nel_faclatam_fixtures import (
        crear_detalle_con_conceptos,
        crear_doc_nel,
        crear_encabezado_liquidado,
        preparar_contrato_nel,
    )

    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(
        det,
        estado_envio=EstadoEnvioNelChoices.ENVIADO_OK,
        cune="",
        trackid="",
    )
    doc.faclatam_peticion = None
    doc.save(update_fields=["faclatam_peticion"])

    with translation.override("en"):
        with pytest.raises(NominaError) as exc:
            NominaElectronicaService.consultar_dian(
                company_id=company_id_nel,
                nomina_electronica_id=doc.id,
            )
        err = exc.value.detail["errors"][0]
        assert err["code"] == "NEL_004"
        assert err["message"] == ("The document has no track ID or CUNE to query")


@pytest.mark.django_db
def test_nel_008_traducido_en(contrato_activo, patch_empresa_nel, company_id_nel):
    from ewoa.nomina.models.nomina_electronica import EstadoEnvioNelChoices
    from ewoa.nomina.tests.nel_faclatam_fixtures import (
        crear_detalle_con_conceptos,
        crear_doc_nel,
        crear_encabezado_liquidado,
        preparar_contrato_nel,
    )

    contrato = preparar_contrato_nel(contrato_activo)
    enc = crear_encabezado_liquidado(contrato)
    det = crear_detalle_con_conceptos(enc, contrato.empleado)
    doc = crear_doc_nel(det, estado_envio=EstadoEnvioNelChoices.SIN_ENVIAR)

    with translation.override("en"):
        with pytest.raises(NominaError) as exc:
            NominaElectronicaService.nota_eliminacion_documento(
                company_id=company_id_nel,
                nomina_electronica_id=doc.id,
                user=None,
            )
        err = exc.value.detail["errors"][0]
        assert err["code"] == "NEL_008"
        assert err["message"] == (
            "Only an accepted payment support document can be deleted"
        )
