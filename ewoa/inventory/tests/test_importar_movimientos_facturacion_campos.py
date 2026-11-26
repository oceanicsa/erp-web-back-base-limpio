"""
Tests de columnas dinámicas para importar movimientos.
"""

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
)
from ewoa.inventory.services.importar_movimientos_facturacion_campos import (
    LLAVE_FORMA_PAGO_DESCRIPCION,
    LLAVE_NUMERO,
    LLAVE_PREFIJO,
    LLAVE_PRODUCTO,
    LLAVE_TARIFA_IVA,
    LLAVE_TERCERO_IDENTIFICACION,
    LLAVE_VENDEDOR_NOMBRE,
    obtener_campos_plantilla_movimientos,
    obtener_filas_ejemplo_plantilla_movimientos,
)
from ewoa.inventory.tests.factories import TipoDocumentoFactory


@pytest.mark.django_db
def test_plantilla_marca_tercero_y_forma_pago_obligatorios():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
    )
    campos = obtener_campos_plantilla_movimientos(tipo)
    por_llave = {c.llave: c for c in campos}
    assert por_llave[LLAVE_TERCERO_IDENTIFICACION].obligatorio is True
    assert por_llave[LLAVE_FORMA_PAGO_DESCRIPCION].obligatorio is True
    assert por_llave[LLAVE_NUMERO].titulo == "NUMERO"


@pytest.mark.django_db
def test_plantilla_tercero_opcional_si_tipo_no_lo_exige():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cab_req_tercero=CabReqTipoDocumentoChoices.NO,
    )
    campos = obtener_campos_plantilla_movimientos(tipo)
    por_llave = {c.llave: c for c in campos}
    assert LLAVE_TERCERO_IDENTIFICACION not in por_llave


@pytest.mark.django_db
def test_plantilla_incluye_vendedor_y_tarifa_iva_si_tipo_lo_configura():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_vendedor=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        det_req_tarifa_iva=CabReqTipoDocumentoChoices.SI_OPCIONAL,
    )
    campos = obtener_campos_plantilla_movimientos(tipo)
    por_llave = {c.llave: c for c in campos}
    assert por_llave[LLAVE_VENDEDOR_NOMBRE].obligatorio is True
    assert LLAVE_TARIFA_IVA in por_llave
    assert por_llave[LLAVE_TARIFA_IVA].obligatorio is False


@pytest.mark.django_db
def test_filas_ejemplo_plantilla_tres_filas_y_agrupacion():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
    )
    campos = obtener_campos_plantilla_movimientos(tipo)
    llaves = {c.llave for c in campos}
    filas = obtener_filas_ejemplo_plantilla_movimientos(tipo, campos)
    assert len(filas) == 3
    for fila in filas:
        assert set(fila.keys()).issubset(llaves)
        assert LLAVE_PRODUCTO in fila
    assert filas[0][LLAVE_PREFIJO] == filas[1][LLAVE_PREFIJO]
    assert filas[0][LLAVE_NUMERO] == filas[1][LLAVE_NUMERO]
    assert filas[2][LLAVE_NUMERO] != filas[0][LLAVE_NUMERO]


@pytest.mark.django_db
def test_plantilla_excel_movimientos_incluye_tres_filas_ejemplo():
    from io import BytesIO

    from openpyxl import load_workbook

    from ewoa.core.models.mixins import obtener_excel_base_de_campos

    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
    )
    campos = obtener_campos_plantilla_movimientos(tipo)
    filas = obtener_filas_ejemplo_plantilla_movimientos(tipo, campos)
    response = obtener_excel_base_de_campos(
        campos,
        f"importar_movimientos_{tipo.codigo}",
        filas_ejemplo=filas,
    )
    wb = load_workbook(BytesIO(response.content))
    sheet = wb.active
    # Unno (3) + fila vacía + títulos (5) + 3 ejemplos; sin pie en hoja datos
    assert sheet.max_row == 8
    assert sheet.cell(row=5, column=1).value is not None
    assert sheet.auto_filter.ref is None
    assert wb.sheetnames[-1] == "Instrucciones"
