# pylint: disable=redefined-outer-name,duplicate-code
"""
Tests — importación saldos inventario (SINV).
"""

from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.db import connection
from openpyxl import Workbook, load_workbook

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.importar_saldos_inventario_constants import (
    MODO_AGREGAR_AJUSTE,
    MODO_PRIMERA_CARGA,
    MODO_REEMPLAZAR,
    OBSERVACION_AJUSTE_SALDOS,
    OBSERVACION_SALDO_INICIAL,
    TIPO_ERR_CANTIDAD_COSTO,
    TIPO_ERR_NO_ENCONTRADO,
    TIPO_ERR_NO_EXISTENCIAS,
    TIPO_ERR_REPETIDO,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, DocumentoItem, SaldoProducto
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.services.importar_saldos_inventario_service import (
    ImportarSaldosInventarioError,
    ImportarSaldosInventarioService,
    clave_descripcion_import,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoConsecutivoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def periodo_abierto():
    return PeriodoFactory(
        anio=2026,
        mes=10,
        estado=EstadoPeriodoChoices.ABIERTO,
    )


@pytest.fixture
def user():
    usuario = UserFactory()
    permisos = (
        ("documento", "add_documento"),
        ("documento", "view_documento"),
        ("documento", "delete_documento"),
        ("documentoitem", "add_documentoitem"),
    )
    for model, codename in permisos:
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="inventory",
            content_type__model=model,
        )
        usuario.user_permissions.add(perm)
    return usuario


def _setup_tipo_sinv(bodega):
    tipo = TipoDocumentoFactory(
        codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO,
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        afecta_inventario=True,
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        es_documento_electronico=False,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.NO,
        det_req_descuento_dinero=CabReqTipoDocumentoChoices.NO,
        det_req_tarifa_iva=CabReqTipoDocumentoChoices.NO,
    )
    TipoDocumentoConsecutivoFactory(
        tipo_documento=tipo,
        bodega=bodega,
        consecutivo=0,
    )
    return tipo


def _importar(user, bodega, archivo, *, modo=MODO_PRIMERA_CARGA, fecha="31/10/2026"):
    return ImportarSaldosInventarioService.procesar_archivo(
        user,
        bodega_id=bodega.id,
        fecha_corte_raw=fecha,
        modo=modo,
        archivo=archivo,
    )


def _sinv_previo_en_bodega(bodega, tipo, producto=None):
    producto = producto or ProductoFactory(
        activo=True, maneja_existencias=True, descripcion="Previo SINV"
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo=bodega.prefijo,
        anulado=False,
        fecha=date(2026, 10, 5),
        observaciones=OBSERVACION_SALDO_INICIAL,
    )
    DocumentoItemFactory(
        documento=doc,
        bodega=bodega,
        producto=producto,
        numero_item=1,
    )
    return doc, producto


def _excel_con_filas(filas):
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
            "Referencia",
            "Descripción",
            "Unidad",
            "Cantidad",
            "Costo unitario",
        ]
    )
    for fila in filas:
        ws.append(fila)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    buf.name = "saldos.xlsx"
    return buf


def test_clave_descripcion_import_solo_recorta_espacios():
    assert clave_descripcion_import("  Café  ") == "Café"
    assert clave_descripcion_import("Café") != clave_descripcion_import("CAFE")


def test_cantidad_cero_genera_error(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    producto = ProductoFactory(
        activo=True,
        maneja_existencias=True,
        descripcion="Arroz premium 1 kg",
    )
    archivo = _excel_con_filas(
        [[producto.referencia or "", producto.descripcion, "Und", 0, 3200]]
    )
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 0
    assert resultado["documento"] is None
    assert any(
        e["tipo_error"] == TIPO_ERR_CANTIDAD_COSTO for e in resultado["errores_detalle"]
    )


def test_importa_fila_valida_crea_sinv(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    producto = ProductoFactory(
        activo=True,
        maneja_existencias=True,
        descripcion="Producto saldo import",
        costo_ultimo=Decimal("10"),
    )
    archivo = _excel_con_filas(
        [[producto.referencia or "", producto.descripcion, "Und", 5, ""]]
    )
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 1
    assert resultado["documento"] is not None
    assert resultado["productos_costo_ultimo"] == 1


def test_fila_sin_cantidad_se_ignora(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    p1 = ProductoFactory(activo=True, maneja_existencias=True, descripcion="P ignore")
    p2 = ProductoFactory(activo=True, maneja_existencias=True, descripcion="P import")
    archivo = _excel_con_filas(
        [
            [p1.referencia or "", p1.descripcion, "Und", "", ""],
            [p2.referencia or "", p2.descripcion, "Und", 3, 100],
        ]
    )
    resultado = _importar(user, bodega, archivo)
    assert resultado["filas_ignoradas_sin_cantidad"] == 1
    assert resultado["cant_items_importados"] == 1


def test_carga_parcial_importa_validas_y_reporta_errores(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    ok = ProductoFactory(activo=True, maneja_existencias=True, descripcion="OK partial")
    archivo = _excel_con_filas(
        [
            [ok.referencia or "", ok.descripcion, "Und", 4, 50],
            ["", "Producto fantasma XYZ", "Und", 2, 10],
        ]
    )
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 1
    assert resultado["documento"] is not None
    assert resultado["cant_con_error"] >= 1
    assert any(
        e["tipo_error"] == TIPO_ERR_NO_ENCONTRADO for e in resultado["errores_detalle"]
    )
    assert resultado["errores_por_causa"]


def test_descripcion_inexistente_genera_error(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    archivo = _excel_con_filas([["", "No hay tal producto", "Und", 5, 1]])
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 0
    assert resultado["documento"] is None
    assert any(
        e["tipo_error"] == TIPO_ERR_NO_ENCONTRADO for e in resultado["errores_detalle"]
    )


def test_producto_repetido_en_archivo(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    p = ProductoFactory(activo=True, maneja_existencias=True, descripcion="Dup test")
    archivo = _excel_con_filas(
        [
            [p.referencia or "", p.descripcion, "Und", 1, 10],
            [p.referencia or "", p.descripcion, "Und", 2, 10],
        ]
    )
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 1
    assert any(
        e["tipo_error"] == TIPO_ERR_REPETIDO for e in resultado["errores_detalle"]
    )


def test_producto_sin_maneja_existencias(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    p = ProductoFactory(
        activo=True,
        maneja_existencias=False,
        descripcion="Servicio sin stock",
    )
    archivo = _excel_con_filas([[p.referencia or "", p.descripcion, "Und", 5, 100]])
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 0
    assert any(
        e["tipo_error"] == TIPO_ERR_NO_EXISTENCIAS for e in resultado["errores_detalle"]
    )


def test_costo_negativo_genera_error(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    p = ProductoFactory(activo=True, maneja_existencias=True, descripcion="Costo neg")
    archivo = _excel_con_filas([[p.referencia or "", p.descripcion, "Und", 2, -5]])
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 0
    assert any(
        e["tipo_error"] == TIPO_ERR_CANTIDAD_COSTO for e in resultado["errores_detalle"]
    )


def test_primera_carga_rechaza_si_ya_hay_sinv_en_bodega(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    tipo = _setup_tipo_sinv(bodega)
    _sinv_previo_en_bodega(bodega, tipo)
    p = ProductoFactory(activo=True, maneja_existencias=True, descripcion="Nuevo")
    archivo = _excel_con_filas([[p.referencia or "", p.descripcion, "Und", 1, 10]])
    with pytest.raises(ImportarSaldosInventarioError) as exc:
        _importar(user, bodega, archivo, modo=MODO_PRIMERA_CARGA)
    assert "ya tiene" in exc.value.detail["message"].lower()


def test_contexto_bodega_informa_sinv_previo(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    tipo = _setup_tipo_sinv(bodega)
    doc, _ = _sinv_previo_en_bodega(bodega, tipo)
    ctx = ImportarSaldosInventarioService.contexto_bodega(user, bodega.id)
    assert ctx["tiene_saldo_inicial"] is True
    assert ctx["documento_saldo_inicial"]["id"] == doc.id


def test_agregar_ajuste_crea_segundo_sinv(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    tipo = _setup_tipo_sinv(bodega)
    _sinv_previo_en_bodega(bodega, tipo)
    p = ProductoFactory(activo=True, maneja_existencias=True, descripcion="Ajuste item")
    archivo = _excel_con_filas([[p.referencia or "", p.descripcion, "Und", 7, 20]])
    resultado = _importar(user, bodega, archivo, modo=MODO_AGREGAR_AJUSTE)
    assert resultado["cant_items_importados"] == 1
    codigo = TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO
    activos = Documento.objects.filter(
        tipo_de_documento__codigo=codigo,
        anulado=False,
        documentos_items__bodega_id=bodega.id,
    ).distinct()
    assert activos.count() == 2
    nuevo = Documento.objects.get(pk=resultado["documento"]["id"])
    assert nuevo.observaciones == OBSERVACION_AJUSTE_SALDOS


def test_reemplazar_anula_sinv_previo(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    tipo = _setup_tipo_sinv(bodega)
    previo, _ = _sinv_previo_en_bodega(bodega, tipo)
    p = ProductoFactory(activo=True, maneja_existencias=True, descripcion="Replace new")
    archivo = _excel_con_filas([[p.referencia or "", p.descripcion, "Und", 9, 15]])
    resultado = _importar(user, bodega, archivo, modo=MODO_REEMPLAZAR)
    assert resultado["cant_items_importados"] == 1
    previo.refresh_from_db()
    assert previo.anulado is True
    codigo = TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO
    assert (
        Documento.objects.filter(
            tipo_de_documento__codigo=codigo,
            anulado=False,
            documentos_items__bodega_id=bodega.id,
        )
        .distinct()
        .count()
        == 1
    )


def test_reemplazar_falla_si_sinv_previo_en_periodo_cerrado(user, periodo_abierto):
    """
    No puede anular un SINV cuyo periodo sigue cerrado.
    """
    bodega = BodegaFactory(activo=True)
    tipo = _setup_tipo_sinv(bodega)
    PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)
    previo = DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo=bodega.prefijo,
        anulado=False,
        fecha=date(2024, 1, 12),
    )
    DocumentoItemFactory(
        documento=previo,
        bodega=bodega,
        producto=ProductoFactory(activo=True, maneja_existencias=True),
        numero_item=1,
    )
    p = ProductoFactory(activo=True, maneja_existencias=True, descripcion="Nuevo rep")
    archivo = _excel_con_filas([[p.referencia or "", p.descripcion, "Und", 2, 5]])
    with pytest.raises(ImportarSaldosInventarioError):
        _importar(user, bodega, archivo, modo=MODO_REEMPLAZAR)


def test_descripcion_sin_coincidencia_exacta_no_encontrado(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    ProductoFactory(activo=True, maneja_existencias=True, descripcion="Café premium")
    ProductoFactory(activo=True, maneja_existencias=True, descripcion="CAFE premium")
    archivo = _excel_con_filas([["", "cafe premium", "Und", 3, 100]])
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 0
    assert any(
        e["tipo_error"] == TIPO_ERR_NO_ENCONTRADO for e in resultado["errores_detalle"]
    )


def test_descripcion_ambigua_cuando_indice_tiene_duplicado_exacto():
    desc = "Producto saldo ambiguo exacto"
    fila = {
        "fila_excel": 5,
        "valores": {
            "descripcion": desc,
            "cantidad": 3,
            "costo_unitario": 100,
        },
    }
    _, error, ignorada = ImportarSaldosInventarioService._validar_fila(
        fila, {desc: None}, set()
    )
    assert not ignorada
    assert error is not None
    assert "misma descripción" in error["error"]


def test_excel_descripcion_con_tilde_matchea_producto(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    ProductoFactory(
        activo=True,
        maneja_existencias=True,
        descripcion="Miel de abeja 500g",
    )
    archivo = _excel_con_filas([["", "Miel de abeja 500g", "Und", 8, 1200]])
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_items_importados"] == 1


def _trigger_inm_documento_item_saldos_activo() -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM pg_trigger t
                JOIN pg_class c ON t.tgrelid = c.oid
                WHERE c.relname = 'inp_documento_item'
                  AND t.tgname = 'trg_inm_documento_item_saldos'
                  AND NOT t.tgisinternal
            )
            """
        )
        return bool(cursor.fetchone()[0])


def test_importacion_persiste_item_y_saldo_si_trigger(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    p = ProductoFactory(
        activo=True,
        maneja_existencias=True,
        descripcion="Saldo kardex test",
    )
    archivo = _excel_con_filas([["", p.descripcion, "Und", 12, 25]])
    resultado = _importar(user, bodega, archivo)
    doc_id = resultado["documento"]["id"]
    item = DocumentoItem.objects.get(documento_id=doc_id, producto=p)
    assert item.cantidad == Decimal("12")
    assert item.costo_unitario == Decimal("25")
    assert item.bodega_id == bodega.id
    if _trigger_inm_documento_item_saldos_activo():
        saldo = SaldoProducto.objects.filter(
            anio=2026,
            mes=10,
            bodega=bodega,
            producto=p,
        ).first()
        assert saldo is not None
        assert saldo.saldo_total == Decimal("12")


@patch(
    "ewoa.importer.utils.s3_error_reports.generate_error_report_s3",
    return_value="https://example.test/saldos-errores.xlsx",
)
def test_errores_validacion_adjuntan_url_s3(mock_s3, user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    archivo = _excel_con_filas([["", "Producto inexistente", "Und", 5, 1]])
    resultado = _importar(user, bodega, archivo)
    assert resultado["cant_con_error"] >= 1
    assert resultado["archivo_errores"] == "https://example.test/saldos-errores.xlsx"
    mock_s3.assert_called_once()


def test_plantilla_excel_contiene_solo_productos_con_existencias(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    ProductoFactory(activo=True, maneja_existencias=True, descripcion="Con stock")
    ProductoFactory(activo=True, maneja_existencias=False, descripcion="Sin stock")
    response = ImportarSaldosInventarioService.plantilla_excel(user, bodega.id)
    wb = load_workbook(BytesIO(response.content), data_only=True)
    ws = wb.active
    filas_datos = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row and any(cell is not None and str(cell).strip() for cell in row):
            filas_datos += 1
    assert filas_datos == 1


def test_plantilla_excel_bloquea_referencia_descripcion_unidad(user, periodo_abierto):
    bodega = BodegaFactory(activo=True)
    _setup_tipo_sinv(bodega)
    ProductoFactory(activo=True, maneja_existencias=True, descripcion="Fila bloqueo")
    response = ImportarSaldosInventarioService.plantilla_excel(user, bodega.id)
    wb = load_workbook(BytesIO(response.content), data_only=True)
    ws = wb.active
    assert ws.protection.sheet
    # fila 2: A-C bloqueadas; D-E editables
    assert ws.cell(row=2, column=1).protection.locked
    assert ws.cell(row=2, column=2).protection.locked
    assert ws.cell(row=2, column=3).protection.locked
    assert not ws.cell(row=2, column=4).protection.locked
    assert not ws.cell(row=2, column=5).protection.locked


def test_resolve_bodega_usuario_no_puede_importar_en_otra_bodega(user):
    bodega_usuario = BodegaFactory(activo=True, prefijo="SU1")
    otra = BodegaFactory(activo=True, prefijo="OT2")
    user.bodega = bodega_usuario
    user.save(update_fields=["bodega"])
    with pytest.raises(ImportarSaldosInventarioError) as exc:
        ImportarSaldosInventarioService.resolve_bodega(user, otra.id)
    assert exc.value.status_code == 403
    assert "importar saldos" in exc.value.detail["message"].lower()


def test_resolve_bodega_administrador_puede_otra_bodega(user):
    bodega_usuario = BodegaFactory(activo=True, prefijo="AD1")
    otra = BodegaFactory(activo=True, prefijo="AD2")
    user.bodega = bodega_usuario
    user.is_staff = True
    user.save(update_fields=["bodega", "is_staff"])
    resuelta = ImportarSaldosInventarioService.resolve_bodega(user, otra.id)
    assert resuelta.id == otra.id
