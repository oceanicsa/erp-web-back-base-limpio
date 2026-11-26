"""Tests — informe compras de activos fijos (HU-AF-04)."""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.services.activo_fijo_documento_service import (
    ActivoFijoDocumentoService,
)
from ewoa.contabilidad.tests.factories import ReglaDepreciacionActivoFijoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)

URL = "/api/contabilidad/informe/compras-activo-fijo/"
MUESTRAS_DIR = (
    Path(settings.ROOT_DIR) / "tmp" / "informes_muestra" / "compras_activo_fijo"
)


def _guardar_muestras() -> bool:
    return os.environ.get("GUARDAR_INFORMES_MUESTRA", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


@pytest.fixture
def tipo_activo():
    return ReglaDepreciacionActivoFijoFactory(
        codigo="COMP",
        descripcion="Equipo de cómputo",
        vida_util_meses=60,
        coeficiente_anual="20.000000",
        activo=True,
    )


@pytest.fixture
def activo_fijo(admin, tipo_activo):
    return ActivoFijo.objects.create(
        codigo="AF000010",
        descripcion="Portátil contabilidad",
        regla_depreciacion=tipo_activo,
        vida_util=60,
        activo=True,
        created_by=admin,
        updated_by=admin,
    )


@pytest.fixture
def bodega_a():
    return BodegaFactory(descripcion="Bodega Principal")


@pytest.fixture
def bodega_b():
    return BodegaFactory(descripcion="Bodega Sucursal")


@pytest.fixture
def tipo_fcp():
    return TipoDocumentoFactory(
        codigo="FCP",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        afecta_inventario=True,
    )


def _factura(tipo_fcp, fecha, prefijo="FC", numero=100):
    from ewoa.common.models.periodo import Periodo

    Periodo.objects.get_or_create(
        anio=fecha.year,
        mes=fecha.month,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    return DocumentoFactory(
        tipo_de_documento=tipo_fcp,
        fecha=fecha,
        prefijo=prefijo,
        numero_documento=numero,
        estado_edicion=0,
        anulado=False,
    )


def _crear_linea(admin, documento, activo, bodega, **overrides):
    data = {
        "documento_id": documento.id,
        "activo_fijo_id": activo.id,
        "bodega_id": bodega.id,
        "cantidad": "1",
        "valor_unitario": "1000000",
        "porcentaje_iva": "19",
        "descuento_porcentaje": "0",
        "descuento_valor": "0",
    }
    data.update(overrides)
    return ActivoFijoDocumentoService.adicionar(admin, data)


_AF_SEQ = 0


def _nuevo_activo(admin, tipo_activo, descripcion="Activo prueba"):
    global _AF_SEQ
    _AF_SEQ += 1
    return ActivoFijo.objects.create(
        codigo=f"AF{900000 + _AF_SEQ:06d}",
        descripcion=f"{descripcion} {_AF_SEQ}",
        regla_depreciacion=tipo_activo,
        vida_util=60,
        activo=True,
        created_by=admin,
        updated_by=admin,
    )


@pytest.mark.django_db
def test_sin_filtros_lista_todas_las_compras(
    api_client, admin, tipo_fcp, tipo_activo, bodega_a, bodega_b
):
    api_client.force_authenticate(admin)
    af1 = _nuevo_activo(admin, tipo_activo, "Compra 1")
    af2 = _nuevo_activo(admin, tipo_activo, "Compra 2")
    doc1 = _factura(tipo_fcp, date(2024, 6, 10), numero=1)
    doc2 = _factura(tipo_fcp, date(2024, 7, 5), numero=2)
    _crear_linea(admin, doc1, af1, bodega_a)
    _crear_linea(
        admin,
        doc2,
        af2,
        bodega_b,
        cantidad="1",
        valor_unitario="1000000",
    )

    resp = api_client.get(URL, {"formato": "json"})
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["sin_datos"] is False
    assert len(data["filas"]) == 2
    assert data["filtros"].get("fecha") == ""
    assert data["filtros"]["bodegas"] == "Todas"
    assert data["filtros"]["filtros_filas"] == []
    assert data["totales"]["total_registros"] == 2
    assert "subtotal" not in data["totales"]
    assert Decimal(data["totales"]["descuento"]) == Decimal("0")
    assert Decimal(data["totales"]["iva"]) == Decimal("380000.00")
    assert Decimal(data["totales"]["total"]) == Decimal("2380000.00")
    assert len(data["grupos"]) == 2
    nombres = {g["bodega"] for g in data["grupos"]}
    assert "Bodega Principal" in nombres
    assert "Bodega Sucursal" in nombres
    assert sum(g["subtotales"]["total_registros"] for g in data["grupos"]) == 2
    # Dentro de cada bodega: fecha ASC
    for grupo in data["grupos"]:
        fechas = [f["fecha"] for f in grupo["filas"]]
        assert fechas == sorted(fechas)


@pytest.mark.django_db
def test_filtro_rango_fechas(api_client, admin, tipo_fcp, tipo_activo, bodega_a):
    api_client.force_authenticate(admin)
    doc_in = _factura(tipo_fcp, date(2024, 6, 15), numero=10)
    doc_out = _factura(tipo_fcp, date(2024, 8, 1), numero=11)
    _crear_linea(admin, doc_in, _nuevo_activo(admin, tipo_activo, "En rango"), bodega_a)
    _crear_linea(admin, doc_out, _nuevo_activo(admin, tipo_activo, "Fuera"), bodega_a)

    resp = api_client.get(
        URL,
        {
            "formato": "json",
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
        },
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    filas = data["filas"]
    assert len(filas) == 1
    assert filas[0]["fecha"] == "2024-06-15"
    assert "FC-10" in filas[0]["numero_factura"] or filas[0]["numero_factura"].endswith(
        "10"
    )
    assert data["filtros"]["filtros_filas"][0][0] == "Fecha"


@pytest.mark.django_db
def test_filtro_bodegas_multiseleccion(
    api_client, admin, tipo_fcp, tipo_activo, bodega_a, bodega_b
):
    api_client.force_authenticate(admin)
    doc = _factura(tipo_fcp, date(2024, 6, 20), numero=20)
    _crear_linea(admin, doc, _nuevo_activo(admin, tipo_activo, "Bod A"), bodega_a)
    doc2 = _factura(tipo_fcp, date(2024, 6, 21), numero=21)
    _crear_linea(admin, doc2, _nuevo_activo(admin, tipo_activo, "Bod B"), bodega_b)

    resp = api_client.get(
        URL,
        {"formato": "json", "bodega_id": f"{bodega_a.id},{bodega_b.id}"},
    )
    assert resp.status_code == 200
    assert len(resp.json()["data"]["filas"]) == 2

    solo_a = api_client.get(URL, {"formato": "json", "bodegas": bodega_a.id})
    assert solo_a.status_code == 200
    filas_a = solo_a.json()["data"]["filas"]
    assert len(filas_a) == 1
    assert filas_a[0]["bodega_id"] == bodega_a.id


@pytest.mark.django_db
def test_columnas_minimas_y_fuente_documento_af(
    api_client, admin, tipo_fcp, activo_fijo, bodega_a, tipo_activo
):
    api_client.force_authenticate(admin)
    doc = _factura(tipo_fcp, date(2024, 6, 15), prefijo="FCP", numero=55)
    _crear_linea(
        admin,
        doc,
        activo_fijo,
        bodega_a,
        cantidad="1",
        valor_unitario="200000",
        porcentaje_iva="19",
    )

    resp = api_client.get(URL)
    assert resp.status_code == 200
    fila = resp.json()["data"]["filas"][0]
    for key in (
        "fecha",
        "numero_factura",
        "tercero",
        "bodega",
        "tipo_activo_fijo",
        "activo_fijo",
        "cantidad",
        "valor_unitario",
        "descuento_total",
        "porcentaje_iva",
        "valor_iva",
        "valor_total",
    ):
        assert key in fila
    assert fila["tipo_activo_fijo"] == tipo_activo.descripcion
    assert fila["activo_fijo_codigo"] == "AF000010"
    assert Decimal(fila["cantidad"]) == Decimal("1")
    assert Decimal(fila["valor_unitario"]) == Decimal("200000")
    assert Decimal(fila["descuento_total"]) == Decimal("0")
    assert Decimal(fila["valor_iva"]) == Decimal("38000.00")
    assert Decimal(fila["valor_total"]) == Decimal("238000.00")


@pytest.mark.django_db
def test_excluye_documentos_anulados(
    api_client, admin, tipo_fcp, tipo_activo, bodega_a
):
    api_client.force_authenticate(admin)
    doc_ok = _factura(tipo_fcp, date(2024, 6, 10), numero=40)
    doc_anulado = _factura(tipo_fcp, date(2024, 6, 11), numero=41)
    _crear_linea(admin, doc_ok, _nuevo_activo(admin, tipo_activo, "Válido"), bodega_a)
    _crear_linea(
        admin, doc_anulado, _nuevo_activo(admin, tipo_activo, "Anulado"), bodega_a
    )
    doc_anulado.anulado = True
    doc_anulado.save(update_fields=["anulado"])

    resp = api_client.get(URL, {"formato": "json"})
    assert resp.status_code == 200
    filas = resp.json()["data"]["filas"]
    assert len(filas) == 1
    assert "40" in filas[0]["numero_factura"]


@pytest.mark.django_db
def test_muestra_descuento_en_fila_y_totales(
    api_client, admin, tipo_fcp, activo_fijo, bodega_a
):
    api_client.force_authenticate(admin)
    doc = _factura(tipo_fcp, date(2024, 6, 15), numero=42)
    # 350000 + IVA 19% - descuento 50000 = 350000 + 66500 - 50000 = 366500
    _crear_linea(
        admin,
        doc,
        activo_fijo,
        bodega_a,
        cantidad="1",
        valor_unitario="350000",
        porcentaje_iva="19",
        descuento_valor="50000",
        descuento_porcentaje="0",
    )

    resp = api_client.get(URL, {"formato": "json"})
    assert resp.status_code == 200
    data = resp.json()["data"]
    fila = data["filas"][0]
    assert Decimal(fila["descuento_total"]) == Decimal("50000.00")
    assert Decimal(fila["valor_iva"]) == Decimal("66500.00")
    assert Decimal(fila["valor_total"]) == Decimal("366500.00")
    assert Decimal(data["totales"]["descuento"]) == Decimal("50000.00")
    assert Decimal(data["totales"]["iva"]) == Decimal("66500.00")
    assert Decimal(data["totales"]["total"]) == Decimal("366500.00")


@pytest.mark.django_db
def test_fecha_invalida_y_rango_invertido(api_client, admin):
    api_client.force_authenticate(admin)
    bad = api_client.get(URL, {"fecha_inicial": "no-fecha"})
    assert bad.status_code == 400
    assert bad.json()["errors"][0]["code"] == "AFINF_002"

    inv = api_client.get(
        URL, {"fecha_inicial": "2024-07-01", "fecha_final": "2024-06-01"}
    )
    assert inv.status_code == 400


@pytest.mark.django_db
def test_formato_invalido(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {"formato": "csv"})
    assert resp.status_code == 400
    assert resp.json()["errors"][0]["field"] == "formato"


@pytest.mark.django_db
def test_export_pdf_y_excel(api_client, admin, tipo_fcp, activo_fijo, bodega_a):
    api_client.force_authenticate(admin)
    doc = _factura(tipo_fcp, date(2024, 6, 12), numero=30)
    _crear_linea(admin, doc, activo_fijo, bodega_a)

    pdf = api_client.get(URL, {"formato": "pdf"})
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    pdf_bytes = b"".join(pdf.streaming_content)
    assert pdf_bytes[:4] == b"%PDF"

    xlsx = api_client.get(URL, {"formato": "excel"})
    assert xlsx.status_code == 200
    assert "spreadsheetml" in xlsx["Content-Type"]
    assert xlsx.content[:2] == b"PK"


@pytest.mark.django_db
def test_sin_datos_json(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {
            "formato": "json",
            "fecha_inicial": "2099-01-01",
            "fecha_final": "2099-12-31",
        },
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["sin_datos"] is True
    assert data["filas"] == []
    assert Decimal(data["totales"]["total"]) == Decimal("0")


@pytest.mark.django_db
@pytest.mark.skipif(
    not _guardar_muestras(),
    reason="Defina GUARDAR_INFORMES_MUESTRA=1 para escribir muestras en tmp/",
)
def test_guardar_pdf_y_excel_muestra(
    api_client, admin, tipo_fcp, activo_fijo, bodega_a, bodega_b, tipo_activo
):
    api_client.force_authenticate(admin)
    tipo_mueble = ReglaDepreciacionActivoFijoFactory(
        codigo="MUEB",
        descripcion="Muebles y enseres",
        vida_util_meses=120,
        coeficiente_anual="10.000000",
        activo=True,
    )
    af_escritorio = ActivoFijo.objects.create(
        codigo="AF000011",
        descripcion="Escritorio ejecutiva",
        regla_depreciacion=tipo_mueble,
        vida_util=120,
        activo=True,
        created_by=admin,
        updated_by=admin,
    )
    af_impresora = ActivoFijo.objects.create(
        codigo="AF000012",
        descripcion="Impresora láser",
        regla_depreciacion=tipo_activo,
        vida_util=60,
        activo=True,
        created_by=admin,
        updated_by=admin,
    )

    doc1 = _factura(tipo_fcp, date(2024, 6, 5), prefijo="FCP", numero=97)
    doc2 = _factura(tipo_fcp, date(2024, 6, 12), prefijo="FCP", numero=98)
    doc3 = _factura(tipo_fcp, date(2024, 6, 18), prefijo="FCP", numero=99)
    doc4 = _factura(tipo_fcp, date(2024, 6, 25), prefijo="FCP", numero=100)

    _crear_linea(
        admin, doc1, activo_fijo, bodega_a, cantidad="1", valor_unitario="1500000"
    )
    _crear_linea(
        admin, doc2, af_escritorio, bodega_a, cantidad="1", valor_unitario="850000"
    )
    _crear_linea(
        admin, doc3, af_impresora, bodega_b, cantidad="1", valor_unitario="420000"
    )
    af_extra_1 = _nuevo_activo(admin, tipo_activo, "AF extra 1")
    af_extra_2 = _nuevo_activo(admin, tipo_activo, "AF extra 2")
    _crear_linea(
        admin, doc4, af_extra_1, bodega_a, cantidad="1", valor_unitario="2100000"
    )
    _crear_linea(
        admin, doc4, af_extra_2, bodega_b, cantidad="1", valor_unitario="640000"
    )

    MUESTRAS_DIR.mkdir(parents=True, exist_ok=True)
    pdf = api_client.get(
        URL,
        {
            "formato": "pdf",
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
        },
    )
    assert pdf.status_code == 200
    (MUESTRAS_DIR / "compras_activo_fijo.pdf").write_bytes(
        b"".join(pdf.streaming_content)
    )

    xlsx = api_client.get(
        URL,
        {
            "formato": "excel",
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
        },
    )
    assert xlsx.status_code == 200
    (MUESTRAS_DIR / "compras_activo_fijo.xlsx").write_bytes(xlsx.content)
