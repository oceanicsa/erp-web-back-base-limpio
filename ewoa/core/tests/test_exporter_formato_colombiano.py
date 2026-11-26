"""Formato colombiano en export Excel/PDF (montos/costos)."""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from ewoa.core.utils.exporter_excel_pdf import (
    ExportarColumnaProp,
    ReportLabGenerator,
    _debe_aplicar_formato_colombiano,
    _formatear_numero_export,
)


@pytest.mark.unit
def test_decimal_aplica_formato_colombiano():
    col = ExportarColumnaProp(llave="costo", titulo="Costo")
    dato = Decimal("1234567.89")
    assert _debe_aplicar_formato_colombiano(dato, col)
    assert _formatear_numero_export(dato, col) == "1.234.567,89"


@pytest.mark.unit
def test_float_aplica_formato_colombiano():
    col = ExportarColumnaProp(llave="precio", titulo="Precio")
    assert _formatear_numero_export(1234.5, col) == "1.234,50"


@pytest.mark.unit
def test_columna_con_decimales_explicitos():
    col = ExportarColumnaProp(
        llave="tarifa",
        titulo="Tarifa",
        cantidad_decimales=2,
        es_numero_formateado=True,
    )
    assert _formatear_numero_export(Decimal("19.5"), col) == "19,50"


@pytest.mark.unit
def test_entero_sin_marcar_no_fuerza_decimales():
    col = ExportarColumnaProp(llave="codigo", titulo="Código")
    assert _formatear_numero_export(1234567, col) == "1.234.567"


@pytest.mark.unit
def test_reportlab_tabla_repite_encabezado_en_cada_pagina():
    columnas = [
        ExportarColumnaProp(llave="nombre", titulo="Descripción"),
        ExportarColumnaProp(llave="activo", titulo="Activo"),
    ]
    data = [{"nombre": f"Fila {i}", "activo": "Sí"} for i in range(3)]

    gen = ReportLabGenerator()
    with patch("ewoa.core.utils.exporter_excel_pdf.Table") as mock_table_cls:
        mock_table_cls.return_value = MagicMock()
        gen._agregar_tabla_datos(columnas, data)

        mock_table_cls.assert_called_once()
        assert mock_table_cls.call_args.kwargs.get("repeatRows") == 1
