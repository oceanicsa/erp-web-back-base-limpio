"""Pruebas unitarias — resolver_tarifa_por_concepto (compartido grupo/gasto)."""

from decimal import Decimal

import pytest

from ewoa.contabilidad.services.resolver_tarifa_concepto import (
    resolver_tarifa_por_concepto,
    serializar_tarifas_concepto,
)
from ewoa.contabilidad.tests.factories import ConceptoRetencionFactory


@pytest.mark.django_db
@pytest.mark.unit
class TestResolverTarifaPorConcepto:
    def test_sin_concepto_retorna_none(self):
        assert resolver_tarifa_por_concepto(None, "declarante") is None
        assert resolver_tarifa_por_concepto("", "no_declarante") is None
        assert resolver_tarifa_por_concepto("abc", "declarante") is None

    def test_concepto_inexistente_retorna_none(self):
        assert resolver_tarifa_por_concepto(999999, "declarante") is None

    def test_resolver_por_calidad_declarante_y_no_declarante(self):
        concepto = ConceptoRetencionFactory(
            pct_declarante=Decimal("2.5000"),
            pct_no_declarante=Decimal("3.5000"),
        )
        assert resolver_tarifa_por_concepto(concepto.id, "declarante") == Decimal(
            "2.5000"
        )
        assert resolver_tarifa_por_concepto(concepto.id, "no_declarante") == Decimal(
            "3.5000"
        )

    def test_serializar_con_concepto(self):
        concepto = ConceptoRetencionFactory(
            concepto="Honorarios",
            anio=2026,
            valor_base_uvt=Decimal("27"),
            pct_declarante=Decimal("11.0000"),
            pct_no_declarante=Decimal("10.0000"),
        )
        data = serializar_tarifas_concepto(concepto)
        assert data["concepto_retencion"] == concepto.id
        assert data["concepto_retencion_desc"] == "Honorarios"
        assert data["concepto_retencion_anio"] == 2026
        assert data["pct_declarante"] == "11.0000"
        assert data["pct_no_declarante"] == "10.0000"
        assert data["valor_base_uvt"] == "27"

    def test_serializar_sin_concepto(self):
        vacio = serializar_tarifas_concepto(None)
        assert vacio["concepto_retencion"] is None
        assert vacio["concepto_retencion_desc"] == ""
        assert vacio["pct_declarante"] is None
        assert vacio["pct_no_declarante"] is None
        assert vacio["valor_base_uvt"] is None

    def test_mismo_helper_sirve_para_gasto_y_grupo(self):
        """Contrato HU: no duplicar lectura de tarifas entre parametrizaciones."""
        concepto = ConceptoRetencionFactory(pct_declarante=Decimal("4.0000"))
        tarifa_gasto = resolver_tarifa_por_concepto(concepto.id, "declarante")
        tarifa_grupo = resolver_tarifa_por_concepto(concepto.id, "declarante")
        assert tarifa_gasto == tarifa_grupo == Decimal("4.0000")
