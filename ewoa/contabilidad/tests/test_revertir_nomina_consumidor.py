"""
Tests consumidor — revertir contabilidad nómina (3 comprobantes).
"""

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
    EVENT_CONTABILIZAR_DOCUMENTO,
    EVENT_REVERTIR_CONTABILIDAD,
    ORIGEN_NOMINA,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.revertir_contabilidad_service import (
    RevertirContabilidadService,
)
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import (
    cuenta_puc,
    entorno_comprobante_nomina,
    nomina_liquidada_con_lineas,
    reglas_nom_cuadre_basico,
    reglas_tres_bloques_cuadre,
    usuario_contador_nomina,
)
from ewoa.core.queue import EventEnvelope

PATCH_DB_CONT = (
    "ewoa.contabilidad.services.contabilizar_documento_service.get_company_db_name"
)
PATCH_DB_REV = (
    "ewoa.contabilidad.services.revertir_contabilidad_service.get_company_db_name"
)


@pytest.fixture(autouse=True)
def _trigger_saldos(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _contabilizar_enc(user, enc) -> None:
    envelope = EventEnvelope.create(
        EVENT_CONTABILIZAR_DOCUMENTO,
        tenant_id=1,
        payload={
            "origen": ORIGEN_NOMINA,
            "documento_id": enc.pk,
            "fecha_contable": "2026-11-30",
            "usuario_disparador_id": user.pk,
        },
        correlation_id=f"nomina-{enc.pk}",
    )
    ContabilizarDocumentoService.procesar_envelope(envelope)


@pytest.mark.django_db
class TestRevertirNominaConsumidor:
    @patch(PATCH_DB_CONT, return_value="default")
    @patch(PATCH_DB_REV, return_value="default")
    def test_revertir_anula_ct_y_limpia_interfaz(self, _rev, _cont):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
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
        debe = cuenta_puc("rv1")
        haber = cuenta_puc("rv2")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[("SALARIO", Decimal("500"))],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
        _contabilizar_enc(user, enc)
        enc.refresh_from_db()
        assert enc.estado_interfaz_contabilidad == INTERFAZADO
        ct_nom = enc.documento_ct_nom_id
        assert ct_nom

        rev = EventEnvelope.create(
            EVENT_REVERTIR_CONTABILIDAD,
            tenant_id=1,
            payload={"origen": ORIGEN_NOMINA, "documento_id": enc.pk},
            correlation_id=f"rev-nomina-{enc.pk}",
        )
        out = RevertirContabilidadService.procesar_envelope(rev)
        enc.refresh_from_db()
        assert out.get("procesado") is True
        assert enc.estado_interfaz_contabilidad == SIN_INTERFAZAR
        assert DocumentoCt.objects.get(pk=ct_nom).anulado is True

    @patch(PATCH_DB_CONT, return_value="default")
    @patch(PATCH_DB_REV, return_value="default")
    def test_revertir_tres_comprobantes(self, _rev, _cont):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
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
            lineas=[
                ("SALARIO", Decimal("200")),
                ("SALUD_EMP", Decimal("200")),
                ("CESANTIAS", Decimal("30")),
                ("SENA", Decimal("10")),
            ],
        )
        reglas_tres_bloques_cuadre(
            cc,
            cuenta_puc("r1"),
            cuenta_puc("r2"),
            cuenta_puc("r3"),
            cuenta_puc("r4"),
            cuenta_puc("r5"),
            cuenta_puc("r6"),
        )
        _contabilizar_enc(user, enc)
        enc.refresh_from_db()
        ids = [
            enc.documento_ct_nom_id,
            enc.documento_ct_prv_id,
            enc.documento_ct_par_id,
        ]
        rev = EventEnvelope.create(
            EVENT_REVERTIR_CONTABILIDAD,
            tenant_id=1,
            payload={"origen": ORIGEN_NOMINA, "documento_id": enc.pk},
            correlation_id=f"rev-nomina-3-{enc.pk}",
        )
        out = RevertirContabilidadService.procesar_envelope(rev)
        enc.refresh_from_db()
        assert out.get("procesado") is True
        assert len(out.get("documento_ct_ids", [])) == 3
        for ct_id in ids:
            assert DocumentoCt.objects.get(pk=ct_id).anulado is True
        assert enc.estado_interfaz_contabilidad == SIN_INTERFAZAR

    @patch(PATCH_DB_CONT, return_value="default")
    @patch(PATCH_DB_REV, return_value="default")
    def test_revertir_idempotente_segunda_vez(self, _rev, _cont):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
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
            lineas=[("SALARIO", Decimal("50")), ("SALUD_EMP", Decimal("50"))],
        )
        reglas_nom_cuadre_basico(cc, cuenta_puc("i1"), cuenta_puc("i2"))
        _contabilizar_enc(user, enc)
        rev = EventEnvelope.create(
            EVENT_REVERTIR_CONTABILIDAD,
            tenant_id=1,
            payload={"origen": ORIGEN_NOMINA, "documento_id": enc.pk},
            correlation_id=f"rev-nomina-idem-{enc.pk}",
        )
        RevertirContabilidadService.procesar_envelope(rev)
        out2 = RevertirContabilidadService.procesar_envelope(rev)
        assert out2.get("idempotente") is True
