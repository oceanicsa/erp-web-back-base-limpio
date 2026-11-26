"""
Tests — importación Excel configuración facturación masiva.
"""

# pylint: disable=redefined-outer-name

from io import BytesIO

import pytest
from openpyxl import Workbook

from ewoa.common.tests.factories import TerceroFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.facturacion_masiva_import import COLUMNAS_IMPORT_CONFIG
from ewoa.inventory.constants.facturacion_masiva_keys import (
    CONFIG_USAR_FACTURACION_MASIVA,
)
from ewoa.inventory.errors.errores_facturacion_masiva import FacturacionMasivaError
from ewoa.inventory.models.facturacion_masiva import (
    FacturacionMasivaTerceroConfig,
    FacturacionMasivaTerceroProducto,
)
from ewoa.inventory.services.facturacion_masiva_import_service import (
    FacturacionMasivaImportService,
    generar_plantilla_excel,
)
from ewoa.inventory.tests.factories import ProductoFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def usuario_gestion(user):
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(FacturacionMasivaTerceroConfig)
    user.user_permissions.add(
        Permission.objects.get(content_type=ct, codename="gestionar_facturacion_masiva")
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_USAR_FACTURACION_MASIVA,
        defaults={"valor_booleano": True},
    )
    return user


def _excel_filas(filas: list[list]):
    wb = Workbook()
    ws = wb.active
    ws.append([titulo for _, titulo in COLUMNAS_IMPORT_CONFIG])
    for fila in filas:
        ws.append(fila)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def test_plantilla_genera_bytes():
    data = generar_plantilla_excel()
    assert len(data) > 100


def test_import_valido(usuario_gestion):
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True, codigo="PMAS1")
    archivo = _excel_filas(
        [[tercero.identificacion, producto.codigo, "1", "2500", "S"]]
    )
    val = FacturacionMasivaImportService.procesar_archivo(
        usuario_gestion, archivo, solo_validar=True
    )
    assert val["valido"] is True
    archivo.seek(0)
    res = FacturacionMasivaImportService.procesar_archivo(
        usuario_gestion, archivo, solo_validar=False
    )
    assert res["cant_terceros"] == 1
    cfg = FacturacionMasivaTerceroConfig.objects.get(tercero=tercero)
    assert FacturacionMasivaTerceroProducto.objects.filter(config=cfg).count() == 1


def test_import_tercero_inexistente(usuario_gestion):
    producto = ProductoFactory(activo=True)
    archivo = _excel_filas([["999999999", producto.codigo, "", "", ""]])
    res = FacturacionMasivaImportService.procesar_archivo(
        usuario_gestion, archivo, solo_validar=True
    )
    assert res["valido"] is False
    assert res["cant_errores"] == 1


def test_validar_dos_veces_mismo_archivo(usuario_gestion):
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True, codigo="PMAS2")
    archivo = _excel_filas(
        [[tercero.identificacion, producto.codigo, "1", "2500", "S"]]
    )
    for _ in range(2):
        archivo.seek(0)
        res = FacturacionMasivaImportService.procesar_archivo(
            usuario_gestion, archivo, solo_validar=True
        )
        assert res["valido"] is True


def test_import_varios_errores_en_una_fila(usuario_gestion):
    archivo = _excel_filas([["", "NOEXISTE", "-1", "x", "Z"]])
    res = FacturacionMasivaImportService.procesar_archivo(
        usuario_gestion, archivo, solo_validar=True
    )
    assert res["valido"] is False
    assert res["cant_errores"] >= 2
    filas = {e["fila"] for e in res["errores"]}
    assert 2 in filas


def test_import_sin_columnas_obligatorias(usuario_gestion):
    wb = Workbook()
    ws = wb.active
    ws.append(["Solo", "Dos"])
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    with pytest.raises(FacturacionMasivaError):
        FacturacionMasivaImportService.procesar_archivo(
            usuario_gestion, buf, solo_validar=True
        )
