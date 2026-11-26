"""Puente contabilidad: revertir, CT anulado, historial y recontabilización.

Casos que deben quedar cubiertos al tocar interfaz CT / eventos cola / manual.
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from unittest.mock import patch

import pytest
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualService,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.revertir_contabilidad_documento_manual_service import (
    RevertirContabilidadDocumentoManualService,
)
from ewoa.contabilidad.tests.factories import DocumentoCtFactory
from ewoa.contabilidad.tests.test_contabilizar_documento_service import (
    _setup_documento_contabilizable,
    _user_contabilidad,
)
from ewoa.contabilidad.tests.test_revertir_contabilidad_service import (
    PATCH_EMPRESA,
    PATCH_MODULO,
    PATCH_TENANT_DB,
    _contabilizar_documento,
)
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_tiene_asiento_ct_vigente,
    payload_estado_contabilizacion,
)

PATCH_TENANT_MANUAL = (
    "ewoa.contabilidad.services.contabilizar_documento_manual_service."
    "resolve_tenant_db_alias"
)
PATCH_TENANT_REVERTIR_MANUAL = (
    "ewoa.contabilidad.services.revertir_contabilidad_documento_manual_service."
    "resolve_tenant_db_alias"
)
PATCH_MODULO_MANUAL = (
    "ewoa.contabilidad.services.contabilizar_documento_manual_service."
    "_modulo_contabilidad_activo"
)
PATCH_MODULO_REVERTIR_MANUAL = (
    "ewoa.contabilidad.services.revertir_contabilidad_documento_manual_service."
    "_modulo_contabilidad_activo"
)


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


@pytest.fixture
def tenant_db_default():
    with (
        patch(PATCH_TENANT_DB, return_value="default"),
        patch(PATCH_TENANT_MANUAL, return_value="default"),
        patch(PATCH_TENANT_REVERTIR_MANUAL, return_value="default"),
    ):
        yield


@pytest.fixture
def empresa_contabilidad():
    with (
        patch(PATCH_EMPRESA, return_value=1),
        patch(PATCH_MODULO, return_value=True),
        patch(PATCH_MODULO_MANUAL, return_value=True),
        patch(PATCH_MODULO_REVERTIR_MANUAL, return_value=True),
    ):
        yield


def _documento_cerrado_sin_interfazar(user):
    doc, _tipo = _setup_documento_contabilizable(user)
    doc.estado_edicion = EstadoEdicionChoices.EDICION_CERRADA
    doc.estado_interfaz_contabilidad = EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
    doc.save(update_fields=["estado_edicion", "estado_interfaz_contabilidad"])
    return doc


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestPayloadEstadoContabilizacion:
    def test_interfazado_muestra_contabilizado(self, tenant_db_default):
        user = _user_contabilidad()
        doc = _documento_cerrado_sin_interfazar(user)
        doc.estado_interfaz_contabilidad = EstadoInterfazContabilidadChoices.INTERFAZADO
        doc.save(update_fields=["estado_interfaz_contabilidad"])
        payload = payload_estado_contabilizacion(doc)
        assert payload["estado_contabilizacion"] == "contabilizado"
        assert payload["puede_contabilizar"] is False

    def test_ct_vigente_sin_estado_interfaz_muestra_contabilizado(
        self, tenant_db_default
    ):
        user = _user_contabilidad()
        doc = _documento_cerrado_sin_interfazar(user)
        DocumentoCtFactory(documento_inv_origen=doc, usuario=user)
        payload = payload_estado_contabilizacion(doc)
        assert payload["estado_contabilizacion"] == "contabilizado"

    def test_ct_anulado_muestra_pendiente(self, tenant_db_default):
        user = _user_contabilidad()
        doc = _documento_cerrado_sin_interfazar(user)
        DocumentoCtFactory(
            documento_inv_origen=doc,
            usuario=user,
            anulado=True,
        )
        payload = payload_estado_contabilizacion(doc)
        assert payload["estado_contabilizacion"] == "pendiente"
        assert payload["puede_contabilizar"] is True
        assert documento_tiene_asiento_ct_vigente(doc) is False

    def test_sin_ct_ni_interfaz_pendiente(self, tenant_db_default):
        user = _user_contabilidad()
        doc = _documento_cerrado_sin_interfazar(user)
        payload = payload_estado_contabilizacion(doc)
        assert payload["estado_contabilizacion"] == "pendiente"
        assert payload["puede_contabilizar"] is True

    def test_en_edicion_oculta_contabilizar_manual(self, tenant_db_default):
        user = _user_contabilidad()
        doc = _documento_cerrado_sin_interfazar(user)
        doc.estado_edicion = EstadoEdicionChoices.EN_EDICION
        doc.save(update_fields=["estado_edicion"])
        payload = payload_estado_contabilizacion(doc)
        assert payload["puede_contabilizar"] is False

    def test_fv_separado_en_edicion_permite_contabilizar_manual(
        self, tenant_db_default
    ):
        from ewoa.inventory.models.documentos import EstadoSeparadoChoices
        from ewoa.inventory.tests.factories import (
            DocumentoFactory,
            FormaDePagoFactory,
        )
        from ewoa.inventory.tests.separado_test_utils import tipo_separado

        user = _user_contabilidad()
        fv = _documento_cerrado_sin_interfazar(user)
        fv.estado_edicion = EstadoEdicionChoices.EN_EDICION
        fv.save(update_fields=["estado_edicion"])
        tipo_sep = tipo_separado()
        DocumentoFactory(
            tipo_de_documento=tipo_sep,
            estado_separado=EstadoSeparadoChoices.FACTURADO,
            documento_factura_separado=fv,
        )
        payload = payload_estado_contabilizacion(fv)
        assert payload["puede_contabilizar"] is True

    def test_fv_con_pago_abono_en_edicion_permite_contabilizar(
        self, tenant_db_default
    ):
        from decimal import Decimal

        from ewoa.inventory.models.documentos import DocumentoPago
        from ewoa.inventory.tests.factories import FormaDePagoFactory

        user = _user_contabilidad()
        fv = _documento_cerrado_sin_interfazar(user)
        fv.estado_edicion = EstadoEdicionChoices.EN_EDICION
        fv.save(update_fields=["estado_edicion"])
        forma = FormaDePagoFactory(activo=True)
        DocumentoPago.objects.create(
            documento=fv,
            forma_pago=forma,
            valor_pago=Decimal("1000"),
            usuario=user,
            es_aplicacion_abono_separado=True,
        )
        payload = payload_estado_contabilizacion(fv)
        assert payload["puede_contabilizar"] is True


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestRecontabilizarTrasRevertir:
    def test_flujo_contabilizar_revertir_recontabilizar_manual(
        self, tenant_db_default, empresa_contabilidad
    ):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        user = _user_contabilidad()
        doc = _documento_cerrado_sin_interfazar(user)

        ct1 = _contabilizar_documento(doc)
        assert ct1.anulado is False
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )

        RevertirContabilidadDocumentoManualService.ejecutar(user, doc.pk)
        doc.refresh_from_db()
        ct1.refresh_from_db()
        assert ct1.anulado is True
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        payload = payload_estado_contabilizacion(doc)
        assert payload["estado_contabilizacion"] == "pendiente"

        result = ContabilizarDocumentoManualService.ejecutar(user, doc.pk)
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        vigentes = DocumentoCt.objects.filter(
            documento_inv_origen_id=doc.pk,
            anulado=False,
        )
        assert vigentes.count() == 1
        ct2 = vigentes.get()
        assert ct2.pk != ct1.pk
        assert result["data"]["documento_ct_id"] == ct2.pk

    def test_contabilizar_cola_no_reusa_ct_anulado(
        self, tenant_db_default, empresa_contabilidad
    ):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        user = _user_contabilidad()
        doc = _documento_cerrado_sin_interfazar(user)
        ct_anulado = DocumentoCtFactory(
            documento_inv_origen=doc,
            usuario=user,
            anulado=True,
        )

        evento = None
        with patch(
            "ewoa.contabilidad.services.contabilizar_documento_service."
            "ContabilizarDocumentoService._notificar_exito_si_aplica"
        ):
            resultado = ContabilizarDocumentoService.contabilizar_documento_inventario(
                doc,
                evento,
            )

        doc.refresh_from_db()
        assert resultado["procesado"] is True
        assert resultado.get("idempotente") is not True
        vigente = DocumentoCt.objects.filter(
            documento_inv_origen_id=doc.pk,
            anulado=False,
        ).get()
        assert vigente.pk != ct_anulado.pk
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
