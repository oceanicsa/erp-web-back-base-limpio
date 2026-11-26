"""
Tests consumidor cola — origen nomina.
"""

# pylint: disable=protected-access

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    INTERFAZADO,
    PENDIENTE_CONTABILIDAD,
)
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_NOMINA,
)
from ewoa.contabilidad.constants.nomina_contabilidad import BLOQUE_NOM
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.motor_reglas_contables.nomina_reglas import (
    ResultadoMotorNomina,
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

PATCH_DB = (
    "ewoa.contabilidad.services.contabilizar_documento_service.get_company_db_name"
)


@pytest.fixture(autouse=True)
def _trigger_saldos(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


@pytest.mark.django_db
class TestContabilizarNominaConsumidor:
    @patch(PATCH_DB, return_value="default")
    def test_procesar_ok_marca_interfazado(self, _db):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
        for codename in ("add_documentoct", "add_documentoctitem"):
            user.user_permissions.add(
                Permission.objects.get(
                    codename=codename,
                    content_type__app_label="contabilidad",
                )
            )
        debe = cuenta_puc("cn1")
        haber = cuenta_puc("cn2")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("300")),
                ("SALUD_EMP", Decimal("300")),
            ],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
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
        out = ContabilizarDocumentoService.procesar_envelope(envelope)
        enc.refresh_from_db()
        assert out.get("procesado") is True
        assert enc.estado_interfaz_contabilidad == INTERFAZADO
        assert enc.documento_ct_nom_id is not None
        doc = DocumentoCt.objects.get(pk=enc.documento_ct_nom_id)
        assert doc.anulado is False
        assert doc.items.count() >= 2
        assert doc.tipo_comprobante.codigo == "NOM"

    @patch(PATCH_DB, return_value="default")
    def test_procesar_sin_reglas_pendiente(self, _db):
        enc, _, _ = nomina_liquidada_con_lineas()
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={"origen": ORIGEN_NOMINA, "documento_id": enc.pk},
            correlation_id=f"nomina-{enc.pk}",
        )
        out = ContabilizarDocumentoService.procesar_envelope(envelope)
        enc.refresh_from_db()
        assert out.get("procesado") is False
        assert enc.estado_interfaz_contabilidad == PENDIENTE_CONTABILIDAD

    @patch(PATCH_DB, return_value="default")
    def test_procesar_tres_bloques_tres_tipos_comprobante(self, _db):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
        for codename in ("add_documentoct", "add_documentoctitem"):
            user.user_permissions.add(
                Permission.objects.get(
                    codename=codename,
                    content_type__app_label="contabilidad",
                )
            )
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("300")),
                ("SALUD_EMP", Decimal("300")),
                ("CESANTIAS", Decimal("80")),
                ("SENA", Decimal("40")),
            ],
        )
        reglas_tres_bloques_cuadre(
            cc,
            cuenta_puc("t1"),
            cuenta_puc("t2"),
            cuenta_puc("t3"),
            cuenta_puc("t4"),
            cuenta_puc("t5"),
            cuenta_puc("t6"),
        )
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_NOMINA,
                "documento_id": enc.pk,
                "fecha_contable": "2026-11-30",
                "usuario_disparador_id": user.pk,
            },
            correlation_id=f"nomina-3bloques-{enc.pk}",
        )
        ContabilizarDocumentoService.procesar_envelope(envelope)
        enc.refresh_from_db()
        assert enc.documento_ct_nom_id
        assert enc.documento_ct_prv_id
        assert enc.documento_ct_par_id
        nom = DocumentoCt.objects.get(pk=enc.documento_ct_nom_id)
        prv = DocumentoCt.objects.get(pk=enc.documento_ct_prv_id)
        par = DocumentoCt.objects.get(pk=enc.documento_ct_par_id)
        assert nom.tipo_comprobante.codigo == "NOM"
        assert prv.tipo_comprobante.codigo == "PRV"
        assert par.tipo_comprobante.codigo == "PAR"

    @patch(PATCH_DB, return_value="default")
    def test_procesar_idempotente_no_duplica_ct(self, _db):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
        for codename in ("add_documentoct", "add_documentoctitem"):
            user.user_permissions.add(
                Permission.objects.get(
                    codename=codename,
                    content_type__app_label="contabilidad",
                )
            )
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[("SALARIO", Decimal("100")), ("SALUD_EMP", Decimal("100"))],
        )
        reglas_nom_cuadre_basico(cc, cuenta_puc("id1"), cuenta_puc("id2"))
        payload = {
            "origen": ORIGEN_NOMINA,
            "documento_id": enc.pk,
            "fecha_contable": "2026-11-30",
            "usuario_disparador_id": user.pk,
        }
        env = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload=payload,
            correlation_id=f"nomina-idem-{enc.pk}",
        )
        out1 = ContabilizarDocumentoService.procesar_envelope(env)
        enc.refresh_from_db()
        ct_id = enc.documento_ct_nom_id
        out2 = ContabilizarDocumentoService.procesar_envelope(env)
        assert out1.get("procesado") is True
        assert out2.get("idempotente") is True
        assert (
            DocumentoCt.objects.filter(
                documento_externo__icontains="NOMINA-NOM"
            ).count()
            == 1
        )
        assert enc.documento_ct_nom_id == ct_id

    @patch(PATCH_DB, return_value="default")
    def test_procesar_recrea_bloque_anulado(self, _db):
        entorno_comprobante_nomina()
        user = usuario_contador_nomina()
        for codename in ("add_documentoct", "add_documentoctitem"):
            user.user_permissions.add(
                Permission.objects.get(
                    codename=codename,
                    content_type__app_label="contabilidad",
                )
            )
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("80")),
                ("SALUD_EMP", Decimal("80")),
                ("CESANTIAS", Decimal("10")),
                ("SENA", Decimal("5")),
            ],
        )
        reglas_tres_bloques_cuadre(
            cc,
            cuenta_puc("ra"),
            cuenta_puc("rb"),
            cuenta_puc("rc"),
            cuenta_puc("rd"),
            cuenta_puc("re"),
            cuenta_puc("rf"),
        )
        payload = {
            "origen": ORIGEN_NOMINA,
            "documento_id": enc.pk,
            "fecha_contable": "2026-11-30",
            "usuario_disparador_id": user.pk,
        }
        env = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload=payload,
            correlation_id=f"nomina-rec-{enc.pk}",
        )
        ContabilizarDocumentoService.procesar_envelope(env)
        enc.refresh_from_db()
        prv_viejo = enc.documento_ct_prv_id
        DocumentoCt.objects.filter(pk=prv_viejo).update(anulado=True)
        out = ContabilizarDocumentoService.procesar_envelope(env)
        enc.refresh_from_db()
        assert out.get("procesado") is True
        assert out.get("idempotente") is not True
        assert enc.documento_ct_prv_id != prv_viejo
        assert DocumentoCt.objects.filter(
            pk=enc.documento_ct_prv_id, anulado=False
        ).exists()

    @patch(
        "ewoa.contabilidad.services.contabilizar_documento_service."
        "MotorReglasNomina.generar"
    )
    @patch(PATCH_DB, return_value="default")
    def test_procesar_descuadre_nomctb_012(self, _db, mock_gen):
        mock_gen.return_value = ResultadoMotorNomina(
            bloques={BLOQUE_NOM: []},
            pendientes=[],
            diferencia={BLOQUE_NOM: Decimal("1")},
        )
        enc, _, _ = nomina_liquidada_con_lineas()
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_NOMINA,
                "documento_id": enc.pk,
                "fecha_contable": "2026-11-30",
            },
            correlation_id=f"nomina-012-{enc.pk}",
        )
        out = ContabilizarDocumentoService.procesar_envelope(envelope)
        enc.refresh_from_db()
        assert out.get("error") == "NOMCTB_012"
        assert enc.estado_interfaz_contabilidad == PENDIENTE_CONTABILIDAD

    @patch(
        "ewoa.contabilidad.services.contabilizar_documento_service."
        "MotorReglasNomina.generar"
    )
    @patch(PATCH_DB, return_value="default")
    def test_procesar_sin_fecha_nomctb_013(self, _db, mock_gen):
        mock_gen.return_value = ResultadoMotorNomina(
            bloques={BLOQUE_NOM: []},
            pendientes=[],
            diferencia={BLOQUE_NOM: Decimal("0")},
        )
        enc = MagicMock()
        enc.pk = 77
        enc.documento_ct_nom_id = None
        enc.fecha_fin = None
        enc.fecha_pago = None
        enc.nombre = "Test"
        qs_path = (
            "ewoa.contabilidad.services.contabilizar_documento_service."
            "NominaEncabezado.objects.filter"
        )
        with patch(qs_path) as mock_filter:
            mock_filter.return_value.first.return_value = enc
            with pytest.raises(ContabilizarDocumentoReglaError) as exc:
                ContabilizarDocumentoService._procesar_nomina(
                    EventEnvelope.create(
                        EVENT_CONTABILIZAR_DOCUMENTO,
                        tenant_id=1,
                        payload={"origen": ORIGEN_NOMINA, "documento_id": 77},
                        correlation_id="nomina-013",
                    ),
                    None,
                )
        assert exc.value.code == "NOMCTB_013"
