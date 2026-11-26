"""Tests — informe de gastos HU-03.

Cubre validaciones, RN-09/10/11, filtros, agregaciones, PDF/Excel
y generación de muestras (GUARDAR_INFORMES_MUESTRA=1).
"""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import ModoDetalleDocumentoChoices
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.informe_gastos_service import InformeGastosService
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/inventario/informe-gastos/"
MUESTRAS_DIR = Path(settings.ROOT_DIR) / "tmp" / "informes_muestra" / "informe_gastos"

pytestmark = pytest.mark.django_db

PARAMS_BASE = {
    "fecha_inicial": "2024-06-01",
    "fecha_final": "2024-06-30",
}


def _guardar_muestras() -> bool:
    return os.environ.get("GUARDAR_INFORMES_MUESTRA", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _escribir_muestra(nombre: str, contenido: bytes) -> Path:
    MUESTRAS_DIR.mkdir(parents=True, exist_ok=True)
    destino = MUESTRAS_DIR / nombre
    destino.write_bytes(contenido)
    return destino


def _response_bytes(response) -> bytes:
    if hasattr(response, "content") and response.content:
        return response.content
    if hasattr(response, "streaming_content"):
        return b"".join(response.streaming_content)
    return b""


def _error_code(response) -> str:
    return response.data["errors"][0]["code"]


def _asegurar_periodo(anio: int = 2024, mes: int = 6) -> Periodo:
    periodo, _ = Periodo.objects.get_or_create(
        anio=anio,
        mes=mes,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    return periodo


def _get_or_create_categoria(codigo: str, nombre: str) -> CategoriaGasto:
    cat = CategoriaGasto.objects.filter(codigo=codigo).first()
    if cat:
        return cat
    return CategoriaGasto.objects.create(codigo=codigo, nombre=nombre, activo=True)


def _get_or_create_gasto(
    codigo: str, nombre: str, categoria: CategoriaGasto | None
) -> Gasto:
    g = Gasto.objects.filter(codigo=codigo).first()
    if g:
        g.categoria = categoria
        g.nombre = nombre
        g.activo = True
        g.save(update_fields=["categoria", "nombre", "activo"])
        return g
    return Gasto.objects.create(
        codigo=codigo, nombre=nombre, categoria=categoria, activo=True
    )


def _crear_linea(
    documento,
    gasto: Gasto,
    *,
    base: str,
    iva: str = "0",
    consumo: str = "0",
    total: str | None = None,
) -> GastoDocumento:
    vb = Decimal(base)
    vi = Decimal(iva)
    vc = Decimal(consumo)
    vt = Decimal(total) if total is not None else (vb + vi + vc)
    return GastoDocumento.objects.create(
        documento=documento,
        gasto=gasto,
        valor_base=vb,
        porcentaje_iva=Decimal("19") if vi else Decimal("0"),
        valor_iva=vi,
        porcentaje_consumo=Decimal("8") if vc else Decimal("0"),
        valor_consumo=vc,
        valor_total=vt,
    )


@pytest.fixture
def setup_informe(admin):
    """Dos gastos (uno con cat, uno sin), doc vigente + anulado (RN-09)."""
    _asegurar_periodo(2024, 6)
    tipo = TipoDocumento.objects.filter(codigo="FCP").first()
    if tipo is None:
        tipo = TipoDocumentoFactory(
            codigo="FCP",
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
    cat = _get_or_create_categoria("ADM", "Administrativos")
    cat2 = _get_or_create_categoria("OPE", "Operativos")
    g1 = _get_or_create_gasto("GTEST01", "Gasto informe 1", cat)
    g2 = _get_or_create_gasto("GTEST02", "Gasto sin cat informe", None)
    g3 = _get_or_create_gasto("GTEST03", "Gasto operativos", cat2)

    tercero_a = TerceroFactory()
    tercero_b = TerceroFactory()

    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2024, 6, 15),
        estado_edicion=1,
        anulado=False,
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
        tercero=tercero_a,
    )
    doc_otro_tercero = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2024, 6, 18),
        estado_edicion=1,
        anulado=False,
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
        tercero=tercero_b,
    )
    doc_anulado = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2024, 6, 16),
        estado_edicion=1,
        anulado=True,
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
        tercero=tercero_a,
    )
    doc_fuera_rango = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2024, 5, 20),
        estado_edicion=1,
        anulado=False,
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
        tercero=tercero_a,
    )

    # Vigente: g1 + g2
    _crear_linea(doc, g1, base="100000", iva="19000", total="119000")
    _crear_linea(doc, g2, base="50000", consumo="4000", total="54000")
    # Segundo doc mismo gasto g1 (agregación) + g3
    _crear_linea(doc_otro_tercero, g1, base="20000", iva="3800", total="23800")
    _crear_linea(doc_otro_tercero, g3, base="80000", iva="15200", total="95200")
    # Anulado: no debe entrar (RN-09)
    _crear_linea(doc_anulado, g1, base="999999", total="999999")
    # Fuera de rango junio
    _crear_linea(doc_fuera_rango, g1, base="1000", total="1000")

    return {
        "doc": doc,
        "doc_otro_tercero": doc_otro_tercero,
        "g1": g1,
        "g2": g2,
        "g3": g3,
        "cat": cat,
        "cat2": cat2,
        "tercero_a": tercero_a,
        "tercero_b": tercero_b,
        # Totales esperados en junio vigentes:
        # g1: 119000 + 23800 = 142800
        # g2: 54000
        # g3: 95200
        # total: 292000
        "total_esperado": Decimal("292000.00"),
        "base_esperada": Decimal("250000.00"),
        "iva_esperado": Decimal("38000.00"),
        "consumo_esperado": Decimal("4000.00"),
    }


# ---------------------------------------------------------------------------
# Autenticación / permisos
# ---------------------------------------------------------------------------


def test_sin_autenticacion(api_client):
    resp = api_client.get(URL, PARAMS_BASE)
    assert resp.status_code in (401, 403, 412)


def test_usuario_sin_permiso(api_client, setup_informe):
    user = UserFactory(is_superuser=False, is_staff=False)
    api_client.force_authenticate(user)
    resp = api_client.get(URL, PARAMS_BASE)
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Validaciones de filtros
# ---------------------------------------------------------------------------


def test_fechas_obligatorias_ambas(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL)
    assert resp.status_code == 400
    assert _error_code(resp) == "GASINF_002"


def test_fecha_inicial_obligatoria(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {"fecha_final": "2024-06-30"})
    assert resp.status_code == 400
    assert _error_code(resp) == "GASINF_002"


def test_fecha_final_obligatoria(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {"fecha_inicial": "2024-06-01"})
    assert resp.status_code == 400
    assert _error_code(resp) == "GASINF_002"


def test_fecha_inicial_mayor_que_final(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {"fecha_inicial": "2024-07-01", "fecha_final": "2024-06-01"},
    )
    assert resp.status_code == 400
    assert _error_code(resp) == "GASINF_002"


def test_fecha_invalida(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {"fecha_inicial": "no-es-fecha", "fecha_final": "2024-06-30"},
    )
    assert resp.status_code == 400
    assert _error_code(resp) == "GASINF_002"


def test_fechas_formato_dd_mm_yyyy(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {"fecha_inicial": "01/06/2024", "fecha_final": "30/06/2024"},
    )
    assert resp.status_code == 200, resp.data
    assert (
        Decimal(resp.data["data"]["totales"]["total"])
        == setup_informe["total_esperado"]
    )


def test_formato_invalido(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {**PARAMS_BASE, "formato": "csv"})
    assert resp.status_code == 400
    assert _error_code(resp) == "GASINF_002"


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("tercero_id", "abc"),
        ("categoria_id", "x"),
        ("gasto_id", "no-num"),
    ],
)
def test_filtro_id_no_numerico(api_client, admin, campo, valor):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {**PARAMS_BASE, campo: valor})
    assert resp.status_code == 400
    assert _error_code(resp) == "GASINF_002"


# ---------------------------------------------------------------------------
# JSON — reglas de negocio y estructura
# ---------------------------------------------------------------------------


def test_informe_json_estructura_completa(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {**PARAMS_BASE, "formato": "json"})
    assert resp.status_code == 200, resp.data
    data = resp.data["data"]

    assert data["sin_datos"] is False
    assert "filtros" in data
    assert "grupos" in data
    assert "filas" in data
    assert "totales" in data

    # 3 gastos distintos (g1 agregado, g2, g3)
    assert len(data["filas"]) == 3
    assert data["totales"]["total_registros"] == 3

    for key in ("valor_base", "valor_iva", "valor_consumo", "total"):
        assert key in data["totales"]

    assert Decimal(data["totales"]["total"]) == setup_informe["total_esperado"]
    assert Decimal(data["totales"]["valor_base"]) == setup_informe["base_esperada"]
    assert Decimal(data["totales"]["valor_iva"]) == setup_informe["iva_esperado"]
    assert (
        Decimal(data["totales"]["valor_consumo"]) == setup_informe["consumo_esperado"]
    )


def test_rn09_excluye_anulados(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    assert resp.status_code == 200
    total = Decimal(resp.data["data"]["totales"]["total"])
    assert total == setup_informe["total_esperado"]
    assert total != Decimal("999999") + setup_informe["total_esperado"]


def test_rn10_sin_categoria(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    data = resp.data["data"]
    cats = {g["categoria"] for g in data["grupos"]}
    assert "Sin categoría" in cats

    fila_sin = next(f for f in data["filas"] if f["gasto_id"] == setup_informe["g2"].id)
    assert fila_sin["categoria"] == "Sin categoría"
    assert fila_sin["categoria_id"] is None

    # RN-10: no se excluye del total general
    assert Decimal(fila_sin["valor_total"]) == Decimal("54000.00")


def test_rn11_siempre_desagrega_base_iva_consumo(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    data = resp.data["data"]

    for fila in data["filas"]:
        for key in ("valor_base", "valor_iva", "valor_consumo", "valor_total"):
            assert key in fila
            assert fila[key] is not None

    for grupo in data["grupos"]:
        st = grupo["subtotales"]
        for key in ("valor_base", "valor_iva", "valor_consumo", "valor_total"):
            assert key in st


def test_porcentaje_participacion_suma_cien(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    filas = resp.data["data"]["filas"]
    suma = sum(Decimal(f["porcentaje_participacion"]) for f in filas)
    assert suma == Decimal("100.00") or abs(suma - Decimal("100")) <= Decimal("0.02")


def test_agrega_mismo_gasto_en_varios_documentos(api_client, admin, setup_informe):
    """g1 aparece en doc + doc_otro_tercero → una sola fila sumada."""
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    filas = resp.data["data"]["filas"]
    fila_g1 = next(f for f in filas if f["gasto_id"] == setup_informe["g1"].id)
    assert Decimal(fila_g1["valor_total"]) == Decimal("142800.00")
    assert Decimal(fila_g1["valor_base"]) == Decimal("120000.00")
    assert Decimal(fila_g1["valor_iva"]) == Decimal("22800.00")


def test_grupos_por_categoria_con_subtotales(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    grupos = {g["categoria"]: g for g in resp.data["data"]["grupos"]}

    assert "Administrativos" in grupos
    assert "Operativos" in grupos
    assert "Sin categoría" in grupos

    adm = grupos["Administrativos"]
    assert len(adm["filas"]) == 1
    assert Decimal(adm["subtotales"]["valor_total"]) == Decimal("142800.00")

    ope = grupos["Operativos"]
    assert Decimal(ope["subtotales"]["valor_total"]) == Decimal("95200.00")

    sin = grupos["Sin categoría"]
    assert Decimal(sin["subtotales"]["valor_total"]) == Decimal("54000.00")


def test_sin_datos_en_rango_sin_movimientos(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {"fecha_inicial": "2025-01-01", "fecha_final": "2025-01-31"},
    )
    assert resp.status_code == 200
    data = resp.data["data"]
    assert data["sin_datos"] is True
    assert data["filas"] == []
    assert Decimal(data["totales"]["total"]) == Decimal("0.00")
    assert data["totales"]["total_registros"] == 0


def test_excluye_fuera_de_rango(api_client, admin, setup_informe):
    """La línea de mayo no entra en junio."""
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    total = Decimal(resp.data["data"]["totales"]["total"])
    assert total == setup_informe["total_esperado"]
    # Si entrara el de mayo sería +1000
    assert total != setup_informe["total_esperado"] + Decimal("1000")


# ---------------------------------------------------------------------------
# Filtros opcionales
# ---------------------------------------------------------------------------


def test_filtro_categoria(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {**PARAMS_BASE, "categoria_id": setup_informe["cat"].id},
    )
    assert resp.status_code == 200
    filas = resp.data["data"]["filas"]
    assert len(filas) == 1
    assert filas[0]["gasto_id"] == setup_informe["g1"].id
    assert Decimal(filas[0]["valor_total"]) == Decimal("142800.00")


def test_filtro_categoria_alias(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {**PARAMS_BASE, "categoria": setup_informe["cat2"].id},
    )
    assert resp.status_code == 200
    assert len(resp.data["data"]["filas"]) == 1
    assert resp.data["data"]["filas"][0]["gasto_id"] == setup_informe["g3"].id


def test_filtro_gasto(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {**PARAMS_BASE, "gasto_id": setup_informe["g2"].id},
    )
    assert resp.status_code == 200
    filas = resp.data["data"]["filas"]
    assert len(filas) == 1
    assert filas[0]["gasto_id"] == setup_informe["g2"].id
    assert Decimal(filas[0]["valor_total"]) == Decimal("54000.00")


def test_filtro_gasto_alias(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {**PARAMS_BASE, "gasto": setup_informe["g3"].id},
    )
    assert resp.status_code == 200
    assert len(resp.data["data"]["filas"]) == 1


def test_filtro_tercero(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {**PARAMS_BASE, "tercero_id": setup_informe["tercero_a"].id},
    )
    assert resp.status_code == 200
    filas = resp.data["data"]["filas"]
    # Solo doc de tercero_a: g1=119000 + g2=54000
    assert len(filas) == 2
    assert Decimal(resp.data["data"]["totales"]["total"]) == Decimal("173000.00")


def test_filtro_tercero_alias(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {**PARAMS_BASE, "tercero": setup_informe["tercero_b"].id},
    )
    assert resp.status_code == 200
    assert Decimal(resp.data["data"]["totales"]["total"]) == Decimal("119000.00")


def test_filtro_combinado_tercero_y_categoria(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {
            **PARAMS_BASE,
            "tercero_id": setup_informe["tercero_b"].id,
            "categoria_id": setup_informe["cat2"].id,
        },
    )
    assert resp.status_code == 200
    filas = resp.data["data"]["filas"]
    assert len(filas) == 1
    assert filas[0]["gasto_id"] == setup_informe["g3"].id


def test_filtro_gasto_inexistente_sin_datos(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {**PARAMS_BASE, "gasto_id": 999999999})
    assert resp.status_code == 200
    assert resp.data["data"]["sin_datos"] is True


def test_filtros_enriquecidos_en_respuesta(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {
            **PARAMS_BASE,
            "categoria_id": setup_informe["cat"].id,
            "gasto_id": setup_informe["g1"].id,
        },
    )
    assert resp.status_code == 200
    filtros = resp.data["data"]["filtros"]
    assert filtros["categoria_id"] == setup_informe["cat"].id
    assert filtros["gasto_id"] == setup_informe["g1"].id
    assert "filtros_filas" in filtros
    # Debe mostrar nombres, no solo IDs
    textos = " ".join(str(x) for fila in filtros["filtros_filas"] for x in fila)
    assert "Administrativos" in textos or "Gasto informe 1" in textos


# ---------------------------------------------------------------------------
# Generación PDF / Excel
# ---------------------------------------------------------------------------


def test_generar_informe_pdf(api_client, admin, setup_informe):
    """Genera el informe de gastos en PDF con datos."""
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {**PARAMS_BASE, "formato": "pdf"})
    assert resp.status_code == 200
    assert resp["Content-Type"] == "application/pdf"
    assert "attachment" in resp.get("Content-Disposition", "")
    assert "informe_gastos" in resp.get("Content-Disposition", "")
    contenido = _response_bytes(resp)
    assert contenido[:4] == b"%PDF"
    assert len(contenido) > 500


def test_contexto_dona_participacion_por_categoria(api_client, admin, setup_informe):
    """
    Participación en dona estándar (arc_path + paleta), no como columna de tabla.
    """
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    assert resp.status_code == 200
    data = resp.data["data"]
    series = data["grafico_participacion"]
    assert len(series) >= 2
    cats = {s["categoria"] for s in series}
    assert "Administrativos" in cats
    assert "Operativos" in cats
    for s in series:
        assert s.get("arc_path")
        assert s.get("color")
        assert "M " in s["arc_path"] and " A " in s["arc_path"]
    suma = sum(Decimal(str(s["porcentaje_dec"])) for s in series)
    assert abs(suma - Decimal("100")) <= Decimal("0.5")


def test_generar_informe_excel(api_client, admin, setup_informe):
    """Genera el informe de gastos en Excel con datos."""
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, {**PARAMS_BASE, "formato": "excel"})
    assert resp.status_code == 200
    assert (
        resp["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in resp.get("Content-Disposition", "")
    assert "informe_gastos" in resp.get("Content-Disposition", "")
    contenido = _response_bytes(resp)
    assert contenido[:2] == b"PK"  # ZIP/xlsx
    assert len(contenido) > 100


def test_generar_pdf_sin_datos(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {
            "fecha_inicial": "2025-01-01",
            "fecha_final": "2025-01-31",
            "formato": "pdf",
        },
    )
    assert resp.status_code == 200
    assert resp["Content-Type"] == "application/pdf"
    assert _response_bytes(resp)[:4] == b"%PDF"


def test_generar_excel_sin_datos(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {
            "fecha_inicial": "2025-01-01",
            "fecha_final": "2025-01-31",
            "formato": "excel",
        },
    )
    assert resp.status_code == 200
    assert "spreadsheetml" in resp["Content-Type"]
    assert _response_bytes(resp)[:2] == b"PK"


def test_generar_pdf_con_filtros(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {
            **PARAMS_BASE,
            "formato": "pdf",
            "categoria_id": setup_informe["cat"].id,
            "tercero_id": setup_informe["tercero_a"].id,
        },
    )
    assert resp.status_code == 200
    assert _response_bytes(resp)[:4] == b"%PDF"


def test_generar_excel_con_filtros(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(
        URL,
        {
            **PARAMS_BASE,
            "formato": "excel",
            "gasto_id": setup_informe["g1"].id,
        },
    )
    assert resp.status_code == 200
    assert _response_bytes(resp)[:2] == b"PK"


def test_formato_json_por_defecto(api_client, admin, setup_informe):
    api_client.force_authenticate(admin)
    resp = api_client.get(URL, PARAMS_BASE)
    assert resp.status_code == 200
    assert "data" in resp.data
    assert "filas" in resp.data["data"]


# ---------------------------------------------------------------------------
# Service unitario (parse)
# ---------------------------------------------------------------------------


def test_parse_params_ok():
    params = InformeGastosService.parse_params(
        {
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
            "tercero_id": "10",
            "categoria_id": "2",
            "gasto_id": "3",
        }
    )
    assert params["fecha_inicial"] == date(2024, 6, 1)
    assert params["fecha_final"] == date(2024, 6, 30)
    assert params["tercero_id"] == 10
    assert params["categoria_id"] == 2
    assert params["gasto_id"] == 3


def test_parse_formato_default_y_validos():
    assert InformeGastosService.parse_formato({}) == "json"
    assert InformeGastosService.parse_formato({"formato": "PDF"}) == "pdf"
    assert InformeGastosService.parse_formato({"formato": "Excel"}) == "excel"


# ---------------------------------------------------------------------------
# Muestras en disco (revisión visual)
# ---------------------------------------------------------------------------


@pytest.mark.informe_muestra
class TestInformeGastosExportMuestras:
    """
    Genera PDF y Excel en disco para revisión visual.

    Ejecutar:
        GUARDAR_INFORMES_MUESTRA=1 docker compose -f testing.local.yml -p erp-web-back-dev \\
            exec django python -m pytest \\
            ewoa/inventory/tests/test_informe_gastos.py::TestInformeGastosExportMuestras -q
    """

    @pytest.fixture(autouse=True)
    def _requiere_guardar_muestras(self):
        if not _guardar_muestras():
            pytest.skip(
                "Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF/Excel de muestra."
            )

    def test_genera_muestra_pdf(self, api_client, admin, setup_informe):
        api_client.force_authenticate(admin)
        resp = api_client.get(URL, {**PARAMS_BASE, "formato": "pdf"})
        assert resp.status_code == 200
        contenido = _response_bytes(resp)
        assert contenido[:4] == b"%PDF"
        destino = _escribir_muestra("informe_gastos.pdf", contenido)
        assert destino.is_file()
        assert destino.stat().st_size > 500

    def test_genera_muestra_excel(self, api_client, admin, setup_informe):
        api_client.force_authenticate(admin)
        resp = api_client.get(URL, {**PARAMS_BASE, "formato": "excel"})
        assert resp.status_code == 200
        contenido = _response_bytes(resp)
        assert contenido[:2] == b"PK"
        destino = _escribir_muestra("informe_gastos.xlsx", contenido)
        assert destino.is_file()
        assert destino.stat().st_size > 100

    def test_genera_muestra_pdf_sin_datos(self, api_client, admin, setup_informe):
        api_client.force_authenticate(admin)
        resp = api_client.get(
            URL,
            {
                "fecha_inicial": "2025-01-01",
                "fecha_final": "2025-01-31",
                "formato": "pdf",
            },
        )
        assert resp.status_code == 200
        destino = _escribir_muestra(
            "informe_gastos_sin_datos.pdf", _response_bytes(resp)
        )
        assert destino.is_file()

    def test_genera_muestra_pdf_varias_categorias(self, api_client, admin):
        """
        PDF con 3+ categorías y montos distintos para validar la torta visualmente.

        Salida: tmp/informes_muestra/informe_gastos/informe_gastos_varias_categorias.pdf
        """
        api_client.force_authenticate(admin)
        _asegurar_periodo(2024, 7)
        tipo = TipoDocumentoFactory(
            codigo="FCMULTI",
            activo=True,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        cat_adm = _get_or_create_categoria("ADM", "Administrativos")
        cat_ope = _get_or_create_categoria("OPE", "Operativos")
        cat_fin = _get_or_create_categoria("FIN", "Financieros")
        cat_com = _get_or_create_categoria("COM", "Comerciales")

        g_adm = _get_or_create_gasto("GMUL01", "Arriendo oficina", cat_adm)
        g_ope = _get_or_create_gasto("GMUL02", "Energía planta", cat_ope)
        g_fin = _get_or_create_gasto("GMUL03", "Intereses bancarios", cat_fin)
        g_com = _get_or_create_gasto("GMUL04", "Comisiones ventas", cat_com)
        g_sin = _get_or_create_gasto("GMUL05", "Gasto sin categoría muestra", None)

        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            fecha=date(2024, 7, 10),
            estado_edicion=1,
            anulado=False,
            modo_detalle=ModoDetalleDocumentoChoices.GASTO,
            tercero=TerceroFactory(),
        )
        _crear_linea(doc, g_adm, base="400000", iva="76000", total="476000")
        _crear_linea(doc, g_ope, base="250000", iva="47500", total="297500")
        _crear_linea(doc, g_fin, base="100000", total="100000")
        _crear_linea(doc, g_com, base="150000", iva="28500", total="178500")
        _crear_linea(doc, g_sin, base="50000", consumo="4000", total="54000")

        resp = api_client.get(
            URL,
            {
                "fecha_inicial": "2024-07-01",
                "fecha_final": "2024-07-31",
                "formato": "pdf",
            },
        )
        assert resp.status_code == 200, resp.data
        contenido = _response_bytes(resp)
        assert contenido[:4] == b"%PDF"
        destino = _escribir_muestra("informe_gastos_varias_categorias.pdf", contenido)
        assert destino.is_file()
        assert destino.stat().st_size > 800

        resp_xlsx = api_client.get(
            URL,
            {
                "fecha_inicial": "2024-07-01",
                "fecha_final": "2024-07-31",
                "formato": "excel",
            },
        )
        assert resp_xlsx.status_code == 200
        destino_x = _escribir_muestra(
            "informe_gastos_varias_categorias.xlsx", _response_bytes(resp_xlsx)
        )
        assert destino_x.is_file()
