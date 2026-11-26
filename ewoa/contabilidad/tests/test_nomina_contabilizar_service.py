"""
Tests — NominaContabilizarService.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest

from ewoa.contabilidad.constants.estado_interfaz_contabilidad import (
    EN_PROCESO,
    INTERFAZADO,
    SIN_INTERFAZAR,
)
from ewoa.contabilidad.errors.errores_nomina_regla_contable import (
    NominaContabilizarEntradaInvalidaError,
    NominaContabilizarEstadoError,
    NominaContabilizarPendienteError,
)
from ewoa.contabilidad.services.nomina_contabilizar_service import (
    NominaContabilizarService,
)
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import (
    cuenta_puc,
    nomina_liquidada_con_lineas,
    reglas_nom_cuadre_basico,
    usuario_reglas_nomina,
)
from ewoa.nomina.models.liquidacion import NominaEncabezado

PATCH_MODULO = (
    "ewoa.contabilidad.services.nomina_contabilizar_service."
    "empresa_tiene_modulo_contabilidad_para_usuario"
)
PATCH_EMPRESA = (
    "ewoa.contabilidad.services.nomina_contabilizar_service._resolver_empresa_id"
)
PATCH_OUTBOX = (
    "ewoa.contabilidad.services.nomina_contabilizar_service."
    "EventOutboxService.registrar_y_publicar_on_commit"
)


@pytest.mark.django_db
class TestNominaContabilizarService:
    @patch(PATCH_MODULO, return_value=True)
    def test_listar_candidatas(self, _mod):
        enc, _, _ = nomina_liquidada_con_lineas()
        NominaEncabezado.objects.filter(pk=enc.pk).update(
            estado_interfaz_contabilidad=SIN_INTERFAZAR,
        )
        data = NominaContabilizarService.listar_candidatas()
        ids = {row["id"] for row in data}
        assert enc.pk in ids

    @patch(PATCH_MODULO, return_value=True)
    def test_preview_sin_reglas_pendiente(self, _mod):
        user = usuario_reglas_nomina()
        enc, _, _ = nomina_liquidada_con_lineas()
        prev = NominaContabilizarService.preview(
            user,
            encabezado_ids=[enc.pk],
            fecha_contable=date(2026, 11, 30),
        )
        doc = prev["documentos"][0]
        assert doc["cuadra"] is False
        assert doc["pendientes"]

    @patch(PATCH_MODULO, return_value=True)
    def test_preview_cuadra_con_reglas(self, _mod):
        user = usuario_reglas_nomina()
        debe = cuenta_puc("d1")
        haber = cuenta_puc("c1")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("800000")),
                ("SALUD_EMP", Decimal("800000")),
            ],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
        prev = NominaContabilizarService.preview(
            user,
            encabezado_ids=[enc.pk],
            fecha_contable=date(2026, 11, 30),
        )
        assert prev["documentos"][0]["cuadra"] is True

    @patch(PATCH_MODULO, return_value=True)
    def test_preview_nomina_no_existe(self, _mod):
        user = usuario_reglas_nomina()
        with pytest.raises(NominaContabilizarEstadoError):
            NominaContabilizarService.preview(
                user,
                encabezado_ids=[999999],
                fecha_contable=None,
            )

    @patch(PATCH_OUTBOX, return_value=None)
    @patch(PATCH_EMPRESA, return_value=1)
    @patch(PATCH_MODULO, return_value=True)
    def test_encolar_marca_en_proceso(self, _mod, _emp, _out):
        user = usuario_reglas_nomina()
        debe = cuenta_puc("e1")
        haber = cuenta_puc("e2")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("100")),
                ("SALUD_EMP", Decimal("100")),
            ],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
        NominaContabilizarService.encolar(
            user,
            encabezado_ids=[enc.pk],
            fecha_contable=date(2026, 11, 30),
        )
        enc.refresh_from_db()
        assert enc.estado_interfaz_contabilidad == EN_PROCESO

    def test_parse_encabezado_ids_invalido_nomctb_014(self):
        with pytest.raises(NominaContabilizarEntradaInvalidaError) as exc:
            NominaContabilizarService.parse_encabezado_ids(["x"])
        assert exc.value.detail["errors"][0]["code"] == "NOMCTB_014"

    def test_parse_fecha_invalida_nomctb_014(self):
        with pytest.raises(NominaContabilizarEntradaInvalidaError) as exc:
            NominaContabilizarService.parse_fecha_contable(
                "no-es-fecha",
                requerida=False,
            )
        assert exc.value.detail["errors"][0]["code"] == "NOMCTB_014"

    @patch(PATCH_OUTBOX, return_value=None)
    @patch(PATCH_EMPRESA, return_value=1)
    @patch(PATCH_MODULO, return_value=True)
    def test_encolar_omite_ya_interfazado(self, _mod, _emp, _out):
        user = usuario_reglas_nomina()
        debe = cuenta_puc("om1")
        haber = cuenta_puc("om2")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("50")),
                ("SALUD_EMP", Decimal("50")),
            ],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
        NominaEncabezado.objects.filter(pk=enc.pk).update(
            estado_interfaz_contabilidad=INTERFAZADO,
        )
        out = NominaContabilizarService.encolar(
            user,
            encabezado_ids=[enc.pk],
            fecha_contable=date(2026, 11, 30),
        )
        assert not out["encolados"]
        assert len(out["omitidos"]) == 1
        assert out["omitidos"][0]["motivo"] == "ya_interfazado"

    @patch(PATCH_MODULO, return_value=True)
    def test_encolar_falla_si_pendiente(self, _mod):
        user = usuario_reglas_nomina()
        enc, _, _ = nomina_liquidada_con_lineas()
        with pytest.raises(NominaContabilizarPendienteError):
            NominaContabilizarService.encolar(
                user,
                encabezado_ids=[enc.pk],
                fecha_contable=date(2026, 11, 30),
            )
