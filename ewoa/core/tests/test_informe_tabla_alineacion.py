import pytest

from ewoa.core.utils.exporter_excel_pdf import (
    ExportarAlineacion,
    ExportarColumnaProp,
    _inferir_alineacion_columna_export,
)
from ewoa.core.utils.informe_tabla_alineacion import alineacion_css_por_tipo


@pytest.mark.unit
def test_alineacion_css_por_tipo_siempre_izquierda():
    for tipo in ("texto", "fecha", "numero", "booleano", "lista"):
        assert alineacion_css_por_tipo(tipo) == "left"


@pytest.mark.unit
def test_inferir_alineacion_export_por_tipo_columna():
    col_fecha = ExportarColumnaProp(llave="fecha", titulo="Fecha", es_fecha=True)
    col_activo = ExportarColumnaProp(llave="activo", titulo="Activo")
    col_costo = ExportarColumnaProp(
        llave="costo",
        titulo="Último costo ($)",
        es_numero_formateado=True,
    )
    assert _inferir_alineacion_columna_export(col_fecha) == ExportarAlineacion.CENTRO
    assert _inferir_alineacion_columna_export(col_activo) == ExportarAlineacion.CENTRO
    assert _inferir_alineacion_columna_export(col_costo) == ExportarAlineacion.DERECHA
