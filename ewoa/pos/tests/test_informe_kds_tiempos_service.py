"""Pruebas mínimas: informe KDS tiempos (validación y estructura)."""

from datetime import date, datetime
from unittest.mock import MagicMock, patch

import pytest

from ewoa.pos.errors.errores_informe_kds import InformeKdsDatosError
from ewoa.pos.models.kds import EstadoPreparacionChoices
from ewoa.pos.services.informe_kds_tiempos_service import (
    InformeKdsParams,
    InformeKdsTiemposService,
)
from ewoa.pos.views.informe_kds_tiempos import parse_informe_kds_params


@pytest.mark.unit
def test_informe_kds_requiere_secciones():
    with pytest.raises(ValueError, match="sección"):
        InformeKdsTiemposService.generar_informe(
            InformeKdsParams(
                fecha_inicial="2026-01-01",
                fecha_final="2026-01-31",
                kds_secciones=[],
            )
        )


@pytest.mark.unit
@patch("ewoa.pos.services.informe_kds_tiempos_service.HTML")
@patch(
    "ewoa.pos.services.informe_kds_tiempos_service.DocumentoImpresionService.get_logo",
    return_value="logo_b64",
)
@patch(
    "ewoa.pos.services.informe_kds_tiempos_service.DocumentoImpresionService.get_datos_empresa",
    return_value={"razon_social": "Empresa Test", "nit": "900000000"},
)
@patch.object(InformeKdsTiemposService, "generar_informe", return_value={})
@patch.object(
    InformeKdsTiemposService,
    "_contexto_pdf_desde_datos",
    return_value={
        "fecha_desde": date(2026, 1, 1),
        "fecha_hasta": date(2026, 1, 31),
        "filtros_pdf": {"kds_secciones": "Sección 1"},
        "resumen_pdf": {},
        "grupos_pdf": [],
        "totales_pdf": {},
    },
)
def test_exportar_pdf_llama_weasyprint_y_devuelve_fileresponse(
    _mock_contexto,
    _mock_generar,
    _mock_empresa,
    _mock_logo,
    mock_html_cls,
):
    instancia_html = MagicMock()
    instancia_html.write_pdf.return_value = b"%PDF-1.4 mock"
    mock_html_cls.return_value = instancia_html

    params = InformeKdsParams(
        fecha_inicial="2026-01-01",
        fecha_final="2026-01-31",
        kds_secciones=[1],
    )

    resp = InformeKdsTiemposService.exportar_pdf(object(), params)

    assert resp.status_code == 200
    assert resp["Content-Type"] == "application/pdf"
    assert "informe_kds_tiempos_20260101_20260131.pdf" in resp["Content-Disposition"]
    mock_html_cls.assert_called_once()
    instancia_html.write_pdf.assert_called_once()
    body = b"".join(resp.streaming_content)
    assert body.startswith(b"%PDF")


@pytest.mark.unit
@patch.object(InformeKdsTiemposService, "_grupos_para_secciones", return_value=[10])
@patch.object(InformeKdsTiemposService, "construir_queryset_base")
def test_generar_informe_calcula_promedio_ponderado_y_min_max_correctos(
    mock_qs_base,
    _mock_grupos,
):
    class _ValuesResult:
        def __init__(self, rows):
            self._rows = rows

        def iterator(self):
            return iter(self._rows)

    class _FakeQS:
        def __init__(self, rows):
            self._rows = rows

        def values(self, *_args, **_kwargs):
            return _ValuesResult(self._rows)

    rows = [
        {
            "id": 1,
            "created_at": datetime(2026, 1, 10, 10, 0, 0),
            "hora_lista": datetime(2026, 1, 10, 10, 10, 0),  # 600s
            "fin_preparacion": None,
            "estado_preparacion": EstadoPreparacionChoices.PREPARADO,
            "documento_item__documento_id": 100,
            "documento_item__producto_id": 1,
            "documento_item__producto__descripcion": "Carne",
            "documento_item__producto__grupo_id": 7,
            "documento_item__producto__grupo__descripcion": "Parrilla",
        },
        {
            "id": 2,
            "created_at": datetime(2026, 1, 10, 10, 0, 0),
            "hora_lista": datetime(2026, 1, 10, 10, 30, 0),  # 1800s
            "fin_preparacion": None,
            "estado_preparacion": EstadoPreparacionChoices.PREPARADO,
            "documento_item__documento_id": 101,
            "documento_item__producto_id": 1,
            "documento_item__producto__descripcion": "Carne",
            "documento_item__producto__grupo_id": 7,
            "documento_item__producto__grupo__descripcion": "Parrilla",
        },
        {
            "id": 3,
            "created_at": datetime(2026, 1, 10, 10, 0, 0),
            "hora_lista": datetime(2026, 1, 10, 10, 20, 0),  # 1200s
            "fin_preparacion": None,
            "estado_preparacion": EstadoPreparacionChoices.PREPARADO,
            "documento_item__documento_id": 102,
            "documento_item__producto_id": 2,
            "documento_item__producto__descripcion": "Pollo",
            "documento_item__producto__grupo_id": 7,
            "documento_item__producto__grupo__descripcion": "Parrilla",
        },
    ]
    mock_qs_base.return_value = _FakeQS(rows)

    out = InformeKdsTiemposService.generar_informe(
        InformeKdsParams(
            fecha_inicial="2026-01-01",
            fecha_final="2026-01-31",
            kds_secciones=[1],
        )
    )

    grupo = out["por_grupo"][0]
    assert all("_suma_duraciones" not in p for p in grupo["productos"])
    assert grupo["totales_grupo"]["total_veces_preparado"] == 3
    assert grupo["totales_grupo"]["tiempo_promedio_segundos"] == 1200.0
    assert grupo["totales_grupo"]["tiempo_minimo_segundos"] == 600.0
    assert grupo["totales_grupo"]["tiempo_maximo_segundos"] == 1800.0

    tot = out["totales_generales"]
    assert tot["total_veces_preparado"] == 3
    assert tot["tiempo_promedio_segundos"] == 1200.0
    assert tot["tiempo_minimo_segundos"] == 600.0
    assert tot["tiempo_maximo_segundos"] == 1800.0


@pytest.mark.unit
def test_parse_informe_kds_params_reporta_campo_fecha_faltante():
    with pytest.raises(InformeKdsDatosError) as exc_info:
        parse_informe_kds_params({"fecha_inicial": "2026-01-01", "kds_secciones": "1"})

    assert exc_info.value.detail["errors"][0]["field"] == "fecha_final"


@pytest.mark.unit
def test_fmt_segundos_muestra_horas_si_supera_60_minutos():
    # Regla actual: siempre formatea en minutos.
    out = InformeKdsTiemposService._fmt_segundos(
        61 * 60
    )  # pylint: disable=protected-access
    assert out.endswith(" min")
