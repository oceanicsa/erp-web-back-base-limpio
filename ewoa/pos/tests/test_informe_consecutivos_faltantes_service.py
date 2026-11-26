"""Pruebas unitarias de huecos de consecutivos (sin base de datos)."""

from __future__ import annotations

import pytest

from ewoa.pos.services.informe_consecutivos_faltantes_service import (
    filas_consecutivos_faltantes_grupo,
    numeros_faltantes_en_secuencia,
)


@pytest.mark.unit
def test_numeros_faltantes_vacio():
    assert numeros_faltantes_en_secuencia(set()) == []


@pytest.mark.unit
def test_numeros_faltantes_un_solo_numero_sin_huecos():
    assert numeros_faltantes_en_secuencia({42}) == []


@pytest.mark.unit
def test_numeros_faltantes_consecutivos_sin_huecos():
    assert numeros_faltantes_en_secuencia({1, 2, 3, 4}) == []


@pytest.mark.unit
def test_numeros_faltantes_hueco_simple():
    assert numeros_faltantes_en_secuencia({1, 3}) == [2]


@pytest.mark.unit
def test_numeros_faltantes_varios_huecos():
    assert numeros_faltantes_en_secuencia({1, 3, 4, 7}) == [2, 5, 6]


@pytest.mark.unit
def test_numeros_faltantes_rango_largo():
    assert numeros_faltantes_en_secuencia({10, 15}) == [11, 12, 13, 14]


@pytest.mark.unit
def test_numeros_faltantes_dos_grupos_separados():
    """Orden global: un solo tramo entre 100 y 104 con hueco interno."""
    assert numeros_faltantes_en_secuencia({100, 102, 104}) == [101, 103]


@pytest.mark.unit
def test_numeros_faltantes_respeta_max_filas():
    assert numeros_faltantes_en_secuencia({1, 100}, max_filas=3) == [2, 3, 4]


@pytest.mark.unit
def test_filas_grupo_hueco_pequeno_detalla_cada_numero():
    filas, total = filas_consecutivos_faltantes_grupo(
        {1, 3, 4},
        codigo="FVE",
        prefijo_fmt="PR",
    )
    assert total == 1
    assert len(filas) == 1
    assert filas[0]["tipo_codigo"] == "FVE"


@pytest.mark.unit
def test_filas_grupo_hueco_grande_una_fila_resumen():
    filas, total = filas_consecutivos_faltantes_grupo(
        {1, 200},
        codigo="FVE",
        prefijo_fmt="PR",
    )
    assert total == 198
    assert len(filas) == 1
    assert "(198)" in filas[0]["numero_fmt"]
    assert "…" in filas[0]["numero_fmt"]
