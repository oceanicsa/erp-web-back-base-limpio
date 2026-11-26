"""
Integración — devolver nómina a borrador encola reversión contable.
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    INTERFAZADO,
    SIN_INTERFAZAR,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_NOMINA,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import (
    cuenta_puc,
    entorno_comprobante_nomina,
    envelope_contabilizar_nomina,
    nomina_liquidada_con_lineas,
    reglas_nom_cuadre_basico,
    usuario_contador_nomina,
    usuario_reabrir_nomina,
)
from ewoa.core.models.evento_cola import EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.nomina.models.liquidacion import EstadoNominaChoices
from ewoa.nomina.services.liquidacion_service import LiquidacionService

PATCH_DB_CONT = (
    "ewoa.contabilidad.services.contabilizar_documento_service.get_company_db_name"
)
PATCH_DB_REV = (
    "ewoa.contabilidad.services.revertir_contabilidad_service.get_company_db_name"
)
PATCH_MODULO_REV = (
    "ewoa.contabilidad.services.reversion_interfaz_contabilidad_service."
    "empresa_tiene_modulo_contabilidad"
)
PATCH_EMPRESA_REV = (
    "ewoa.contabilidad.services.reversion_interfaz_contabilidad_service."
    "_resolver_empresa_id"
)


@pytest.fixture
def on_commit_flush():
    callbacks: list = []

    def _capture(func, *args, **kwargs):
        callbacks.append(func)

    def _flush():
        pending = list(callbacks)
        callbacks.clear()
        for callback in pending:
            callback()

    with patch("django.db.transaction.on_commit", side_effect=_capture):
        yield _flush


@pytest.fixture(autouse=True)
def _trigger_saldos(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


@pytest.mark.django_db
class TestNominaDevolverBorradorContabilidad:
    @patch(
        "ewoa.contabilidad.services.contabilizar_documento_service."
        "ContabilizarDocumentoService._notificar_exito_si_aplica"
    )
    @patch(PATCH_EMPRESA_REV, return_value=1)
    @patch(PATCH_MODULO_REV, return_value=True)
    @patch(PATCH_DB_CONT, return_value="default")
    def test_devolver_borrador_encola_evento_revertir(
        self,
        _db,
        _mod,
        _emp,
        _notif,
        on_commit_flush,
    ):
        entorno_comprobante_nomina()
        contador = usuario_contador_nomina()
        for codename in ("add_documentoct", "add_documentoctitem"):
            contador.user_permissions.add(
                Permission.objects.get(
                    codename=codename,
                    content_type__app_label="contabilidad",
                )
            )
        reabrir = usuario_reabrir_nomina()
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[("SALARIO", Decimal("400")), ("SALUD_EMP", Decimal("400"))],
        )
        reglas_nom_cuadre_basico(cc, cuenta_puc("db1"), cuenta_puc("db2"))
        ContabilizarDocumentoService.procesar_envelope(
            envelope_contabilizar_nomina(
                enc.pk,
                user_id=contador.pk,
                correlation_id=f"nomina-dev-{enc.pk}",
            )
        )
        enc.refresh_from_db()
        assert enc.estado_interfaz_contabilidad == INTERFAZADO

        devuelta = LiquidacionService.devolver_borrador(reabrir, enc.pk)
        on_commit_flush()

        assert devuelta.estado == EstadoNominaChoices.BORRADOR
        assert EventoCola.objects.filter(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_REVERTIR_CONTABILIDAD,
            origen=ORIGEN_NOMINA,
            referencia_id=enc.pk,
        ).exists()

    @patch(
        "ewoa.contabilidad.services.contabilizar_documento_service."
        "ContabilizarDocumentoService._notificar_exito_si_aplica"
    )
    @patch(PATCH_EMPRESA_REV, return_value=1)
    @patch(PATCH_MODULO_REV, return_value=True)
    @patch(PATCH_DB_REV, return_value="default")
    @patch(PATCH_DB_CONT, return_value="default")
    def test_devolver_borrador_y_consumir_revierte_ct(
        self,
        _cont,
        _rev,
        _mod,
        _emp,
        _notif,
        on_commit_flush,
    ):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
        reabrir = usuario_reabrir_nomina()
        for codename in (
            "add_documentoct",
            "add_documentoctitem",
            "change_documentoct",
        ):
            user.user_permissions.add(
                Permission.objects.get(
                    codename=codename,
                    content_type__app_label="contabilidad",
                )
            )
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[("SALARIO", Decimal("120")), ("SALUD_EMP", Decimal("120"))],
        )
        reglas_nom_cuadre_basico(cc, cuenta_puc("dr1"), cuenta_puc("dr2"))
        ContabilizarDocumentoService.procesar_envelope(
            envelope_contabilizar_nomina(
                enc.pk,
                user_id=user.pk,
                correlation_id=f"nomina-dr-{enc.pk}",
            )
        )
        enc.refresh_from_db()
        ct_nom = enc.documento_ct_nom_id

        LiquidacionService.devolver_borrador(reabrir, enc.pk)
        on_commit_flush()

        evento = EventoCola.objects.filter(
            event_type=EVENT_REVERTIR_CONTABILIDAD,
            origen=ORIGEN_NOMINA,
            referencia_id=enc.pk,
        ).first()
        assert evento is not None
        envelope = EventEnvelope.create(
            evento.event_type,
            evento.tenant_id,
            payload=evento.payload,
            correlation_id=evento.correlation_id,
        )
        with patch(PATCH_DB_REV, return_value="default"):
            RevertirContabilidadService.procesar_envelope(envelope)

        enc.refresh_from_db()
        assert enc.estado_interfaz_contabilidad == SIN_INTERFAZAR
        assert enc.documento_ct_nom_id == ct_nom
