"""Pruebas acotadas del informe de propinas (parseo de query y utilidades)."""

from __future__ import annotations

from datetime import date

import pytest
from django.http import QueryDict

from ewoa.pos.errors.errores_informe_propinas import InformePropinasValidationError
from decimal import Decimal

from ewoa.pos.services.informe_propinas_service import (
    FilaPropina,
    InformePropinasService,
    MODO_DETALLADO,
    MODO_TOTALIZADO,
    _resumen_forma_pago_desde_filas,
)


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_propinas_params_desde_query_minimo():
    q = QueryDict(mutable=True)
    q.setlist("fecha_inicial", ["2026-04-01"])
    q.setlist("fecha_final", ["2026-04-05"])
    q.setlist("bodega", ["7"])
    q.setlist("modo", ["detallado"])

    p = InformePropinasService.params_desde_query(q)
    assert p.fecha_inicial == date(2026, 4, 1)
    assert p.fecha_final == date(2026, 4, 5)
    assert p.bodega_id == 7
    assert p.modo == MODO_DETALLADO
    assert p.por_vendedor is False


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_propinas_params_por_vendedor_true():
    q = QueryDict(mutable=True)
    q["fecha_inicial"] = "2026-04-01"
    q["fecha_final"] = "2026-04-10"
    q["bodega_id"] = "3"
    q["modo"] = "totalizado"
    q["por_vendedor"] = "true"

    p = InformePropinasService.params_desde_query(q)
    assert p.modo == MODO_TOTALIZADO
    assert p.por_vendedor is True


@pytest.mark.unit
def test_informe_propinas_params_fecha_final_antes_de_inicial():
    q = QueryDict(mutable=True)
    q["fecha_inicial"] = "2026-04-10"
    q["fecha_final"] = "2026-04-01"
    q["bodega"] = "1"
    q["modo"] = "detallado"

    with pytest.raises(InformePropinasValidationError) as exc:
        InformePropinasService.params_desde_query(q)
    assert exc.value.detail["errors"][0]["field"] == "fecha_final"


@pytest.mark.unit
def test_informe_propinas_params_modo_invalido():
    q = QueryDict(mutable=True)
    q["fecha_inicial"] = "2026-04-01"
    q["fecha_final"] = "2026-04-02"
    q["bodega"] = "1"
    q["modo"] = "otro"

    with pytest.raises(InformePropinasValidationError) as exc:
        InformePropinasService.params_desde_query(q)
    assert exc.value.detail["errors"][0]["field"] == "modo"


@pytest.mark.unit
def test_resumen_forma_pago_totalizado_discrimina_cada_forma():
    filas = [
        FilaPropina(
            fecha_fmt="01/04/2026",
            factura_fmt="FV 01-1",
            forma_codigo="Efectivo",
            propina=Decimal("1000"),
            propina_fmt="1.000",
            vendedor="V1",
            categoria="efectivo",
        ),
        FilaPropina(
            fecha_fmt="01/04/2026",
            factura_fmt="FV 01-2",
            forma_codigo="Tarjeta débito",
            propina=Decimal("500"),
            propina_fmt="500",
            vendedor="V1",
            categoria="tarjetas",
        ),
        FilaPropina(
            fecha_fmt="02/04/2026",
            factura_fmt="FV 01-3",
            forma_codigo="Efectivo",
            propina=Decimal("200"),
            propina_fmt="200",
            vendedor="V1",
            categoria="efectivo",
        ),
    ]
    resumen = _resumen_forma_pago_desde_filas(filas)
    assert [r["label"] for r in resumen] == ["Efectivo", "Tarjeta débito"]
    assert resumen[0]["valor_fmt"] == "1.200,00"
    assert resumen[1]["valor_fmt"] == "500,00"
