"""Pruebas — utilidades cuantía mínima exógena y UVT tenant."""

from decimal import Decimal

import pytest

from ewoa.contabilidad.models.uvt import Uvt
from ewoa.contabilidad.tests.factories import UvtFactory
from ewoa.contabilidad.tests.factories_dian_exogena import DianExogenaFormatoFactory
from ewoa.contabilidad.utils.exogena_formato_utils import (
    calcular_cuantia_minima_pesos,
    obtener_valor_uvt_vigente,
    resolve_db_alias,
)


@pytest.mark.django_db
def test_obtener_valor_uvt_vigente_usa_anio_gravable():
    UvtFactory(valor=Decimal("47000"), anio=2024)
    UvtFactory(valor=Decimal("49000"), anio=2025)

    valor_2024 = obtener_valor_uvt_vigente(using="default", anio=2024)
    valor_2025 = obtener_valor_uvt_vigente(using="default", anio=2025)

    assert valor_2024 == Decimal("47000")
    assert valor_2025 == Decimal("49000")


@pytest.mark.django_db
def test_obtener_valor_uvt_sin_anio_no_asume_fallback():
    """Sin UVT del año pedido → None (no usa otro año)."""
    UvtFactory(valor=Decimal("49000"), anio=2025)
    assert obtener_valor_uvt_vigente(using="default", anio=2024) is None


@pytest.mark.django_db
def test_calcular_cuantia_minima_pesos_desde_replica_tenant():
    UvtFactory(valor=Decimal("47000"), anio=2024)

    pesos = calcular_cuantia_minima_pesos(
        Decimal("10"),
        using="default",
        anio=2024,
    )

    assert pesos == Decimal("470000.000000")


@pytest.mark.django_db
def test_resolve_db_alias_usa_bd_del_formato():
    formato = DianExogenaFormatoFactory(formato=1001)
    assert resolve_db_alias(formato) == formato._state.db


@pytest.mark.django_db
def test_sin_uvt_en_tenant_devuelve_cero():
    """Util de conversión sigue en 0 (p. ej. preview); la generación bloquea aparte."""
    Uvt.objects.all().delete()

    pesos = calcular_cuantia_minima_pesos(
        Decimal("5"),
        using="default",
        anio=2024,
    )

    assert pesos == Decimal("0")


@pytest.mark.django_db
def test_generar_bloquea_si_falta_uvt_del_anio(monkeypatch):
    from ewoa.contabilidad.errors.errores_exogena_generar import (
        ExogenaGenerarUvtAnioNoEncontradoError,
    )
    from ewoa.contabilidad.services.dian_exogena_generar_service import (
        DianExogenaGenerarService,
    )

    Uvt.objects.all().delete()
    with pytest.raises(ExogenaGenerarUvtAnioNoEncontradoError) as exc:
        DianExogenaGenerarService._cuantia_minima_pesos_o_error(
            Decimal("10"), using="default", anio=2026
        )
    assert exc.value.detail["errors"][0]["code"] == "EXOGEN_009"
