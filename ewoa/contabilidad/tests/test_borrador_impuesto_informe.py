"""
Tests — exportación informe borrador de impuestos (PDF / Excel / JSON).

Para generar PDFs de muestra en disco y visualizarlos localmente:

    GUARDAR_INFORMES_MUESTRA=1 docker compose -f testing.local.yml exec django \\
      python -m pytest ewoa/contabilidad/tests/test_borrador_impuesto_informe.py::test_genera_pdf_muestra_iva -v

Archivos en: ``erp-web-back/tmp/informes_muestra/borrador_impuesto/``
"""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest

from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.borrador_impuesto import (
    BorradorImpuestoCasilla,
    BorradorImpuestoParametrizacion,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.borrador_impuesto_constants import (
    TipoImpuestoBorradorChoices,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory, SaldoContableFactory

URL_CALCULAR = "/api/contabilidad/borrador-impuestos/preview/calcular/"
URL_INFORME = "/api/contabilidad/borrador-impuestos/preview/informe/"


def _destino_muestras() -> Path:
    destino = Path("tmp/informes_muestra/borrador_impuesto")
    destino.mkdir(parents=True, exist_ok=True)
    return destino


def _setup_preview_iva(api_client, admin, periodo):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="413501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    SaldoContableFactory(
        anio=periodo.anio,
        mes=periodo.mes,
        cuenta_contable=cuenta,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("1500000.50"),
        total_creditos=Decimal("0"),
    )
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.IVA,
        numero_casilla="27",
    ).first()
    BorradorImpuestoParametrizacion.objects.create(casilla=casilla, formula="413501")
    payload = {
        "tipo_impuesto": TipoImpuestoBorradorChoices.IVA,
        "anio": periodo.anio,
        "mes": periodo.mes,
    }
    response = api_client.post(URL_CALCULAR, payload, format="json")
    assert response.status_code == 200
    return payload


def _setup_preview_retencion(api_client, admin, periodo):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="236501",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    SaldoContableFactory(
        anio=periodo.anio,
        mes=periodo.mes,
        cuenta_contable=cuenta,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("850000"),
        total_creditos=Decimal("0"),
    )
    casilla = BorradorImpuestoCasilla.objects.filter(
        tipo_impuesto=TipoImpuestoBorradorChoices.RETENCION,
        numero_casilla="27",
        tipo_par="base",
    ).first()
    BorradorImpuestoParametrizacion.objects.create(casilla=casilla, formula="236501")
    payload = {
        "tipo_impuesto": TipoImpuestoBorradorChoices.RETENCION,
        "anio": periodo.anio,
        "mes": periodo.mes,
    }
    response = api_client.post(URL_CALCULAR, payload, format="json")
    assert response.status_code == 200
    return payload


@pytest.mark.django_db
def test_informe_pdf_responde_binario(api_client, admin):
    periodo = PeriodoFactory(anio=2024, mes=3)
    payload = _setup_preview_iva(api_client, admin, periodo)

    response = api_client.get(URL_INFORME, {**payload, "formato": "pdf"})
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert contenido[:4] == b"%PDF"
    assert len(contenido) > 500


@pytest.mark.django_db
def test_informe_excel_responde_xlsx(api_client, admin):
    from io import BytesIO
    from zipfile import ZipFile

    periodo = PeriodoFactory(anio=2024, mes=4)
    payload = _setup_preview_iva(api_client, admin, periodo)

    response = api_client.get(URL_INFORME, {**payload, "formato": "excel"})
    assert response.status_code == 200
    assert "spreadsheetml" in response["Content-Type"]
    assert response.content[:2] == b"PK"
    with ZipFile(BytesIO(response.content)) as zf:
        media = [n for n in zf.namelist() if n.startswith("xl/media/")]
        drawings = [n for n in zf.namelist() if "drawing" in n]
        assert media, "El Excel debe incluir el logo (xl/media/)"
        assert drawings, "El Excel debe anclar el logo (drawings)"
        drawing_xml = zf.read(drawings[0]).decode()
        assert "oneCellAnchor" in drawing_xml or "twoCellAnchor" in drawing_xml


@pytest.mark.django_db
def test_informe_contexto_formulario_y_periodos_multiples(api_client, admin):
    from ewoa.contabilidad.services.borrador_impuesto_constants import (
        etiqueta_formulario_dian,
    )
    from ewoa.contabilidad.services.borrador_impuesto_informe_service import (
        BorradorImpuestoInformeService,
    )

    assert etiqueta_formulario_dian(TipoImpuestoBorradorChoices.IVA) == "300 - IVA"
    assert (
        etiqueta_formulario_dian(TipoImpuestoBorradorChoices.RETENCION)
        == "350 - Retención"
    )
    assert "ICA" in etiqueta_formulario_dian(TipoImpuestoBorradorChoices.ICA)

    periodo_a = PeriodoFactory(anio=2024, mes=1)
    PeriodoFactory(anio=2024, mes=2)
    payload = _setup_preview_iva(api_client, admin, periodo_a)

    ctx = BorradorImpuestoInformeService.build_report_context(
        admin,
        {
            "tipo_impuesto": payload["tipo_impuesto"],
            "anio": 2024,
            "mes": 1,
            "meses": "1,2",
        },
    )
    assert ctx["titulo_informe"] == "Borrador de impuestos"
    assert ctx["subtitulo_informe"] == "300 - IVA"
    assert ctx["filtros"]["formulario_dian"] == "300 - IVA"
    assert ctx["filtros"]["periodo"] == "01/2024, 02/2024"
    assert len(ctx["filtros"]["periodos"]) == 2
    assert ctx["logo_base64"]  # empresa o fallback Oceanic


@pytest.mark.django_db
@pytest.mark.informe_muestra
def test_genera_pdf_muestra_iva(api_client, admin):
    if os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1":
        pytest.skip("Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF de muestra")

    periodo = PeriodoFactory(anio=2024, mes=3)
    payload = _setup_preview_iva(api_client, admin, periodo)
    destino = _destino_muestras()

    pdf = api_client.get(URL_INFORME, {**payload, "formato": "pdf"})
    assert pdf.status_code == 200
    ruta_pdf = destino / "borrador_impuestos_300_2024_03.pdf"
    ruta_pdf.write_bytes(b"".join(pdf.streaming_content))
    assert ruta_pdf.stat().st_size > 1000

    xlsx = api_client.get(URL_INFORME, {**payload, "formato": "excel"})
    ruta_xlsx = destino / "borrador_impuestos_300_2024_03.xlsx"
    ruta_xlsx.write_bytes(xlsx.content)
    assert ruta_xlsx.stat().st_size > 500


@pytest.mark.django_db
@pytest.mark.informe_muestra
def test_genera_pdf_muestra_retencion_350(api_client, admin):
    if os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1":
        pytest.skip("Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF de muestra")

    periodo = PeriodoFactory(anio=2024, mes=5)
    payload = _setup_preview_retencion(api_client, admin, periodo)
    destino = _destino_muestras()

    pdf = api_client.get(URL_INFORME, {**payload, "formato": "pdf"})
    assert pdf.status_code == 200
    ruta_pdf = destino / "borrador_impuestos_350_2024_05.pdf"
    ruta_pdf.write_bytes(b"".join(pdf.streaming_content))
    assert ruta_pdf.stat().st_size > 1000

    xlsx = api_client.get(URL_INFORME, {**payload, "formato": "excel"})
    ruta_xlsx = destino / "borrador_impuestos_350_2024_05.xlsx"
    ruta_xlsx.write_bytes(xlsx.content)
    assert ruta_xlsx.stat().st_size > 500


@pytest.mark.django_db
@pytest.mark.informe_muestra
def test_genera_pdf_muestra_ica(api_client, admin):
    if os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1":
        pytest.skip("Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF de muestra")

    periodo = PeriodoFactory(anio=2024, mes=6)
    api_client.force_authenticate(user=admin)
    payload = {
        "tipo_impuesto": TipoImpuestoBorradorChoices.ICA,
        "anio": periodo.anio,
        "mes": periodo.mes,
    }
    calc = api_client.post(URL_CALCULAR, payload, format="json")
    assert calc.status_code == 200
    actividad = calc.data["data"]["actividades"][0]
    casillas = {c["numero_casilla"]: c for c in actividad["casillas"]}

    api_client.put(
        "/api/contabilidad/borrador-impuestos/preview/valores/",
        {
            **payload,
            "valores": [
                {
                    "casilla_id": casillas["B1"]["casilla_id"],
                    "ica_actividad_id": actividad["id"],
                    "valor": "5000000",
                },
                {
                    "casilla_id": casillas["B2"]["casilla_id"],
                    "ica_actividad_id": actividad["id"],
                    "valor": "200000",
                },
                {
                    "casilla_id": casillas["C1"]["casilla_id"],
                    "ica_actividad_id": actividad["id"],
                    "valor": "0.966",
                },
            ],
        },
        format="json",
    )

    destino = _destino_muestras()
    pdf = api_client.get(URL_INFORME, {**payload, "formato": "pdf"})
    assert pdf.status_code == 200
    ruta_pdf = destino / "borrador_impuestos_ICA_2024_06.pdf"
    ruta_pdf.write_bytes(b"".join(pdf.streaming_content))
    assert ruta_pdf.stat().st_size > 1000
