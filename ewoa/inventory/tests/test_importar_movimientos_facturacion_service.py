"""
Tests de importación masiva de movimientos de facturación.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.services.importar_movimientos_facturacion_service import (
    _validar_periodos_cerrados_en_rango,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, OrigenChoices
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.services.importar_movimientos_facturacion_campos import (
    CLASES_IMPORTACION_V1,
    LLAVE_CANTIDAD,
    LLAVE_FECHA,
    LLAVE_FORMA_PAGO_DESCRIPCION,
    LLAVE_NUMERO,
    LLAVE_PRECIO_COSTO,
    LLAVE_PREFIJO,
    LLAVE_PRODUCTO,
    llaves_item_para_tipo,
    obtener_campos_plantilla_movimientos,
)
from ewoa.inventory.services.importar_movimientos_facturacion_service import (
    ImportarMovimientosFacturacionError,
    ImportarMovimientosFacturacionService,
    _agrupar_filas,
    _leer_filas_excel,
    _resolver_bodega_id,
    listar_tipos_documento_importables,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _user_super():
    user = UserFactory()
    user.is_superuser = True
    user.save()
    return user


def _excel_desde_filas(tipo, filas: list[dict]) -> SimpleUploadedFile:
    campos = obtener_campos_plantilla_movimientos(tipo)
    wb = Workbook()
    ws = wb.active
    ws.append([c.titulo_con_obligatorio() for c in campos])
    llaves = [c.llave for c in campos]
    for fila in filas:
        ws.append([fila.get(llave) for llave in llaves])
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return SimpleUploadedFile(
        "movimientos.xlsx",
        buffer.read(),
        content_type=XLSX_CONTENT_TYPE,
    )


def _setup_tipo_bodega_producto():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        cab_req_tercero=CabReqTipoDocumentoChoices.NO,
        cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        cab_req_vendedor=CabReqTipoDocumentoChoices.NO,
        cab_req_dir_despacho=CabReqTipoDocumentoChoices.NO,
        cab_req_orden_de_compra=CabReqTipoDocumentoChoices.NO,
        cab_req_contrato=CabReqTipoDocumentoChoices.NO,
        cab_req_observacion=CabReqTipoDocumentoChoices.NO,
        det_req_tarifa_iva=CabReqTipoDocumentoChoices.NO,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.NO,
        det_req_observacion=CabReqTipoDocumentoChoices.NO,
        es_documento_electronico=False,
        afecta_inventario=False,
    )
    bodega = BodegaFactory(prefijo="IM1")
    producto = ProductoFactory(codigo="IMP001", maneja_existencias=False)
    forma_pago = FormaDePagoFactory(descripcion="Efectivo Import", activo=True)
    PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
    consecutivo, _ = TipoDocumentoConsecutivo.objects.get_or_create(
        tipo_documento=tipo,
        bodega=bodega,
        defaults={"consecutivo": 0},
    )
    consecutivo.consecutivo = 0
    consecutivo.save()
    return tipo, bodega, producto, forma_pago


def _fila_base(bodega, producto, forma_pago, numero=1, **extra):
    data = {
        LLAVE_NUMERO: numero,
        LLAVE_PREFIJO: bodega.prefijo,
        LLAVE_FECHA: "2024-01-10",
        LLAVE_FORMA_PAGO_DESCRIPCION: forma_pago.descripcion,
        LLAVE_PRODUCTO: producto.codigo,
        LLAVE_CANTIDAD: 1,
        LLAVE_PRECIO_COSTO: 1000,
    }
    for key, value in extra.items():
        if key == "cantidad":
            data[LLAVE_CANTIDAD] = value
        elif key == "precio_costo":
            data[LLAVE_PRECIO_COSTO] = value
        elif key == "fecha":
            data[LLAVE_FECHA] = value
        else:
            data[key] = value
    return data


@pytest.mark.django_db
def test_listar_tipos_solo_clases_facturacion_habilitadas():
    user = _user_super()
    TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        activo=True,
    )
    TipoDocumentoFactory(clase_documento=99, activo=True)
    ids_clase = set(CLASES_IMPORTACION_V1)
    tipos = listar_tipos_documento_importables(user)
    assert tipos
    for t in tipos:
        assert t["clase_documento"] in ids_clase


@pytest.mark.django_db
def test_listar_tipos_incluye_movimiento_es_excluye_traslado_y_saldo_inicial():
    user = _user_super()
    mov_entrada = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        activo=True,
        codigo="IMPMOV-E",
    )
    mov_traslado = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        naturaleza=TipoDocumentoConstants.NATURALEZA_TRASLADO,
        activo=True,
        codigo="IMPMOV-T",
    )
    saldo_cxc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        activo=True,
        codigo="IMPSICXC",
    )
    tipos = listar_tipos_documento_importables(user)
    ids = {t["id"] for t in tipos}
    assert mov_entrada.id in ids
    assert mov_traslado.id not in ids
    assert saldo_cxc.id not in ids


@pytest.mark.django_db
def test_leer_y_agrupar_filas_excel():
    tipo, bodega, producto, forma_pago = _setup_tipo_bodega_producto()
    archivo = _excel_desde_filas(
        tipo,
        [
            _fila_base(bodega, producto, forma_pago, numero=1, cantidad=2),
            _fila_base(
                bodega,
                producto,
                forma_pago,
                numero=1,
                cantidad=1,
                precio_costo=500,
            ),
        ],
    )
    campos = obtener_campos_plantilla_movimientos(tipo)
    llaves_item = llaves_item_para_tipo(tipo)
    filas, errores, _bloqueados = _leer_filas_excel(archivo, campos, llaves_item)
    assert not errores
    assert len(filas) == 2
    grupos, errores_agrupar = _agrupar_filas(filas, tipo)
    assert not errores_agrupar
    assert len(grupos) == 1
    assert grupos[0].grupo == f"{bodega.prefijo.upper()}|1"
    assert len(grupos[0].items) == 2


@pytest.mark.django_db
def test_resolver_bodega_prefijo_sin_distinguir_mayusculas():
    bodega = BodegaFactory(prefijo="pg", activo=True)
    assert _resolver_bodega_id("pg") == bodega.id
    assert _resolver_bodega_id("PG") == bodega.id
    assert _resolver_bodega_id("Pg") == bodega.id


@pytest.mark.django_db
def test_validar_periodos_rango_importacion_rechaza_periodo_cerrado():
    PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)
    msg = _validar_periodos_cerrados_en_rango(date(2024, 1, 10))
    assert msg is not None
    assert "cerrado" in msg.lower()
    assert "importación" in msg.lower()


@pytest.mark.django_db
def test_validar_periodos_rango_lista_todos_los_cerrados_en_rango():
    PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.CERRADO)
    PeriodoFactory(anio=2024, mes=2, estado=EstadoPeriodoChoices.CERRADO)
    PeriodoFactory(anio=2024, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
    msg = _validar_periodos_cerrados_en_rango(date(2024, 1, 10))
    assert msg is not None
    assert "enero 2024" in msg.lower()
    assert "febrero 2024" in msg.lower()
    assert "marzo 2024" not in msg.lower()


@pytest.mark.django_db
def test_validar_archivo_rechaza_si_periodo_cerrado_en_rango():
    user = _user_super()
    tipo, bodega, producto, forma_pago = _setup_tipo_bodega_producto()
    Periodo.objects.filter(anio=2024, mes=1).update(
        estado=EstadoPeriodoChoices.CERRADO
    )
    archivo = _excel_desde_filas(
        tipo,
        [
            _fila_base(
                bodega,
                producto,
                forma_pago,
                numero=11,
                fecha=date(2024, 1, 15),
            ),
        ],
    )
    resultado = ImportarMovimientosFacturacionService.validar_archivo(
        user, tipo.id, archivo
    )
    assert resultado["cant_validos"] == 0
    assert resultado["cant_con_error"] == 1
    detalle = resultado["errores_detalle"][0]
    assert detalle["columna"] == "FECHA"
    assert "cerrado" in detalle["error"].lower()


@pytest.mark.django_db
def test_validar_archivo_documento_valido_sin_persistir():
    user = _user_super()
    tipo, bodega, producto, forma_pago = _setup_tipo_bodega_producto()
    archivo = _excel_desde_filas(
        tipo,
        [
            _fila_base(
                bodega,
                producto,
                forma_pago,
                numero=10,
                fecha=date(2024, 1, 15),
                precio_costo=2500,
            ),
        ],
    )
    antes = Documento.objects.count()
    resultado = ImportarMovimientosFacturacionService.validar_archivo(
        user, tipo.id, archivo
    )
    assert Documento.objects.count() == antes
    assert resultado["cant_validos"] == 1
    assert resultado["cant_con_error"] == 0
    assert resultado["documentos"][0]["importable"] is True


@pytest.mark.django_db
def test_importar_rechaza_duplicado_mismo_numero_grupo_excel():
    user = _user_super()
    tipo, bodega, producto, forma_pago = _setup_tipo_bodega_producto()
    fila = _fila_base(
        bodega,
        producto,
        forma_pago,
        numero=88,
        fecha=date(2024, 1, 22),
        cantidad=1,
        precio_costo=50,
    )
    archivo = _excel_desde_filas(tipo, [fila])
    r1 = ImportarMovimientosFacturacionService.procesar_archivo(
        user, tipo.id, archivo
    )
    assert r1["cant_creados"] == 1
    doc = Documento.objects.get(id=r1["documentos_creados"][0]["documento_id"])
    assert doc.numero_grupo_importacion == 88

    archivo2 = _excel_desde_filas(tipo, [fila])
    r2 = ImportarMovimientosFacturacionService.procesar_archivo(
        user, tipo.id, archivo2
    )
    assert r2["cant_creados"] == 0
    assert r2["cant_con_error"] == 1
    assert "Ya existe" in r2["errores_detalle"][0]["error"]


@pytest.mark.django_db
def test_importar_grupo_crea_documento():
    user = _user_super()
    tipo, bodega, producto, forma_pago = _setup_tipo_bodega_producto()
    fila = _fila_base(
        bodega,
        producto,
        forma_pago,
        numero=20,
        fecha=date(2024, 1, 20),
        cantidad=3,
        precio_costo=100,
    )
    archivo = _excel_desde_filas(tipo, [fila])
    resultado = ImportarMovimientosFacturacionService.procesar_archivo(
        user, tipo.id, archivo
    )
    assert resultado["cant_creados"] == 1
    doc_id = resultado["documentos_creados"][0]["documento_id"]
    doc = Documento.objects.get(id=doc_id)
    assert doc.origen == OrigenChoices.IMPORTADO


@pytest.mark.django_db
def test_obtener_tipo_documento_rechaza_clase_no_habilitada():
    user = _user_super()
    tipo = TipoDocumentoFactory(clase_documento=99, activo=True)
    with pytest.raises(ImportarMovimientosFacturacionError):
        ImportarMovimientosFacturacionService.obtener_tipo_documento(user, tipo.id)


@pytest.mark.django_db
@pytest.mark.unit
class TestImportarMovimientosFacturacionApi:
    @pytest.fixture
    def client_autenticado(self):
        user = _user_super()
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    @pytest.fixture(autouse=True)
    def _sin_permisos_plan(self):
        from unittest.mock import patch

        with patch(
            "ewoa.inventory.views.importar_movimientos_facturacion."
            "ImportarMovimientosFacturacionViewSet.get_permissions",
            return_value=[],
        ):
            yield

    def test_tipos_documento_http_ok(self, client_autenticado):
        TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )
        response = client_autenticado.get(
            "/api/inventario/importar-movimientos-facturacion/tipos-documento/"
        )
        assert response.status_code == status.HTTP_200_OK
        assert "data" in response.data

    def test_validar_sin_archivo_400(self, client_autenticado):
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=True,
        )
        response = client_autenticado.post(
            "/api/inventario/importar-movimientos-facturacion/validar/",
            {"tipo_documento_id": tipo.id},
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
