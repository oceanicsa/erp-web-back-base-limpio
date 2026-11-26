"""Paginación y truncado del informe de consecutivos faltantes."""

from __future__ import annotations

import pytest
from django.http import QueryDict

from ewoa.pos.errors.errores_informe_consecutivos_faltantes import (
    InformeConsecutivosFaltantesValidationError,
)
from ewoa.pos.services.informe_consecutivos_faltantes_service import (
    MAX_FILAS_CONSECUTIVOS_FALTANTES,
    _AcumuladorFilasInforme,
    _parse_paginacion_filas,
    filas_consecutivos_faltantes_grupo,
)


@pytest.mark.unit
def test_acumulador_filas_trunca_con_total_real():
    numeros = set(range(1, 10005, 2))
    bloque, total = filas_consecutivos_faltantes_grupo(
        numeros,
        codigo="FVE",
        prefijo_fmt="P1",
    )
    assert total > MAX_FILAS_CONSECUTIVOS_FALTANTES

    acum = _AcumuladorFilasInforme(
        offset=0,
        limite=MAX_FILAS_CONSECUTIVOS_FALTANTES,
        filas=[],
    )
    acum.agregar_bloque(bloque)

    assert len(acum.filas) == MAX_FILAS_CONSECUTIVOS_FALTANTES
    assert acum.filas_generadas == len(bloque)
    assert acum.hay_mas_filas


@pytest.mark.unit
def test_acumulador_filas_offset_limite():
    filas = [{"tipo_codigo": "X", "numero_fmt": str(i)} for i in range(10)]
    acum = _AcumuladorFilasInforme(offset=3, limite=4, filas=[])
    acum.agregar_bloque(filas)

    assert len(acum.filas) == 4
    assert acum.filas[0]["numero_fmt"] == "3"
    assert acum.filas_generadas == 10
    assert acum.hay_mas_filas


@pytest.mark.unit
def test_parse_paginacion_defaults():
    q = QueryDict(mutable=True)
    offset, limite = _parse_paginacion_filas(q)
    assert offset == 0
    assert limite == 500


@pytest.mark.unit
def test_parse_paginacion_limite_invalido():
    q = QueryDict(mutable=True)
    q["limite"] = "99999"
    with pytest.raises(InformeConsecutivosFaltantesValidationError) as exc:
        _parse_paginacion_filas(q)
    assert exc.value.detail["errors"][0]["code"] == "POSCON_010"
