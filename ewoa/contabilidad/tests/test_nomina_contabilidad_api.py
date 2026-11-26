"""
Tests API — contabilización de nómina.
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from ewoa.contabilidad.constants.nomina_contabilidad import BLOQUE_NOM
from ewoa.contabilidad.tests.nomina_contabilidad_helpers import (
    cuenta_puc,
    nomina_liquidada_con_lineas,
    reglas_nom_cuadre_basico,
    usuario_reglas_nomina,
)
from ewoa.users.tests.factories import UserFactory

PATCH_MODULO = (
    "ewoa.contabilidad.services.nomina_contabilizar_service."
    "empresa_tiene_modulo_contabilidad_para_usuario"
)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
class TestNominaContabilidadApi:
    def test_reglas_sin_permiso_403(self, api_client):
        user = UserFactory()
        api_client.force_authenticate(user=user)
        resp = api_client.get("/api/contabilidad/nomina/reglas/")
        assert resp.status_code == 403

    def test_reglas_list_ok(self, api_client):
        user = usuario_reglas_nomina()
        api_client.force_authenticate(user=user)
        resp = api_client.get("/api/contabilidad/nomina/reglas/")
        assert resp.status_code == 200
        assert "data" in resp.json()
        assert "resumen" in resp.json()

    def test_catalogo_ok(self, api_client):
        user = usuario_reglas_nomina()
        api_client.force_authenticate(user=user)
        resp = api_client.get("/api/contabilidad/nomina/reglas/catalogo/")
        assert resp.status_code == 200
        assert len(resp.json()["data"]) > 0

    @patch(PATCH_MODULO, return_value=True)
    def test_post_regla(self, _mod, api_client):
        user = usuario_reglas_nomina()
        api_client.force_authenticate(user=user)
        debe = cuenta_puc("api1")
        enc, _, cc = nomina_liquidada_con_lineas()
        resp = api_client.post(
            "/api/contabilidad/nomina/reglas/",
            {
                "centro_costo": cc.pk,
                "bloque": BLOQUE_NOM,
                "codigo_concepto": "SALARIO",
                "tipo_regla": "devengo",
                "cuenta_contable": debe.pk,
                "naturaleza": "D",
                "tercero_modo": "empleado",
            },
            format="json",
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["configurado"] is True
        assert enc.pk

    @patch(PATCH_MODULO, return_value=True)
    def test_candidatas_y_preview(self, _mod, api_client):
        user = usuario_reglas_nomina()
        api_client.force_authenticate(user=user)
        debe = cuenta_puc("api2")
        haber = cuenta_puc("api3")
        enc, _, cc = nomina_liquidada_con_lineas(
            lineas=[
                ("SALARIO", Decimal("200")),
                ("SALUD_EMP", Decimal("200")),
            ],
        )
        reglas_nom_cuadre_basico(cc, debe, haber)
        resp = api_client.get("/api/contabilidad/nomina/contabilizar/candidatas/")
        assert resp.status_code == 200
        prev = api_client.post(
            "/api/contabilidad/nomina/contabilizar/preview/",
            {
                "encabezado_ids": [enc.pk],
                "fecha_contable": "2026-11-30",
            },
            format="json",
        )
        assert prev.status_code == 200
        assert prev.json()["data"]["documentos"][0]["cuadra"] is True
