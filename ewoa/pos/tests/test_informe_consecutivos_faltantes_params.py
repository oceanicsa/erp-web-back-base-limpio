"""Parseo de query del informe de consecutivos faltantes."""

from __future__ import annotations

from datetime import date

import pytest
from django.http import QueryDict

from ewoa.pos.errors.errores_informe_consecutivos_faltantes import (
    InformeConsecutivosFaltantesValidationError,
)
from ewoa.pos.services.informe_consecutivos_faltantes_service import (
    InformeConsecutivosFaltantesService,
    _fmt_periodo_cabecera,
)


@pytest.mark.unit
def test_params_desde_query_rango_y_alias():
    q = QueryDict(mutable=True)
    q["fecha_desde"] = "2026-10-01"
    q["fecha_hasta"] = "2026-10-26"
    q["bodega_id"] = "3"

    p = InformeConsecutivosFaltantesService.params_desde_query(q)
    assert p.fecha_desde == date(2026, 10, 1)
    assert p.fecha_hasta == date(2026, 10, 26)
    assert p.bodega_id == 3


@pytest.mark.unit
def test_params_desde_query_fecha_unica_legacy():
    q = QueryDict(mutable=True)
    q["fecha"] = "2026-10-26"
    q["bodega"] = "1"

    p = InformeConsecutivosFaltantesService.params_desde_query(q)
    assert p.fecha_desde == date(2026, 10, 26)
    assert p.fecha_hasta == date(2026, 10, 26)


@pytest.mark.unit
def test_params_fecha_hasta_antes_de_desde():
    q = QueryDict(mutable=True)
    q["fecha_desde"] = "2026-10-26"
    q["fecha_hasta"] = "2026-10-01"
    q["bodega"] = "1"

    with pytest.raises(InformeConsecutivosFaltantesValidationError) as exc:
        InformeConsecutivosFaltantesService.params_desde_query(q)
    assert exc.value.detail["errors"][0]["field"] == "fecha_hasta"


@pytest.mark.unit
def test_fmt_periodo_cabecera():
    d = date(2026, 10, 1)
    assert _fmt_periodo_cabecera(d, d) == "01/10/2026 a 01/10/2026"
    assert _fmt_periodo_cabecera(d, date(2026, 10, 26)) == (
        "01/10/2026 a 26/10/2026"
    )
