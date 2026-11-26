# pylint: disable=redefined-outer-name
"""
Tests API — importar saldos inventario.
"""

from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APIClient

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.importar_saldos_inventario_constants import (
    MODO_PRIMERA_CARGA,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    ProductoFactory,
    TipoDocumentoConsecutivoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

BASE = "/api/inventario/importar-saldos-inventario"


@pytest.fixture
def periodo_abierto():
    return PeriodoFactory(
        anio=2026,
        mes=10,
        estado=EstadoPeriodoChoices.ABIERTO,
    )


@pytest.fixture
def usuario_import_saldos():
    user = UserFactory()
    for model, codename in (
        ("documento", "add_documento"),
        ("documento", "view_documento"),
        ("documentoitem", "add_documentoitem"),
    ):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="inventory",
            content_type__model=model,
        )
        user.user_permissions.add(perm)
    return user


@pytest.fixture
def setup_saldos(periodo_abierto):
    bodega = BodegaFactory(activo=True)
    tipo = TipoDocumentoFactory(
        codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_INVENTARIO,
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        afecta_inventario=True,
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.NO,
        det_req_descuento_dinero=CabReqTipoDocumentoChoices.NO,
        det_req_tarifa_iva=CabReqTipoDocumentoChoices.NO,
    )
    TipoDocumentoConsecutivoFactory(tipo_documento=tipo, bodega=bodega, consecutivo=0)
    producto = ProductoFactory(
        activo=True,
        maneja_existencias=True,
        descripcion="API saldo product",
        costo_ultimo=Decimal("5"),
    )
    return {"bodega": bodega, "producto": producto}


def _excel_bytes(filas):
    wb = Workbook()
    ws = wb.active
    ws.append(["Referencia", "Descripción", "Unidad", "Cantidad", "Costo unitario"])
    for fila in filas:
        ws.append(fila)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_api_campos_importar(usuario_import_saldos):
    client = APIClient()
    client.force_authenticate(user=usuario_import_saldos)
    response = client.get(f"{BASE}/campos-importar/")
    assert response.status_code == 200
    assert any("Descripción" in campo for campo in response.data["fields"])


def test_api_contexto_bodega_sin_sinv(usuario_import_saldos, setup_saldos):
    client = APIClient()
    client.force_authenticate(user=usuario_import_saldos)
    bodega_id = setup_saldos["bodega"].id
    response = client.get(f"{BASE}/contexto-bodega/", {"bodega_id": bodega_id})
    assert response.status_code == 200
    assert response.data["data"]["bodega_id"] == bodega_id
    assert response.data["data"]["tiene_saldo_inicial"] is False


def test_api_importar_crea_documento(usuario_import_saldos, setup_saldos):
    ctx = setup_saldos
    producto = ctx["producto"]
    excel = _excel_bytes(
        [[producto.referencia or "", producto.descripcion, "Und", 6, ""]]
    )
    uploaded = SimpleUploadedFile(
        "saldos.xlsx",
        excel,
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    client = APIClient()
    client.force_authenticate(user=usuario_import_saldos)
    response = client.post(
        f"{BASE}/importar/",
        {
            "archivo": uploaded,
            "bodega_id": ctx["bodega"].id,
            "fecha_corte": "31/10/2026",
            "modo": MODO_PRIMERA_CARGA,
        },
        format="multipart",
    )
    assert response.status_code == 200, response.data
    data = response.data["data"]
    assert data["cant_items_importados"] == 1
    assert data["documento"] is not None


def test_api_plantilla_excel_devuelve_xlsx(usuario_import_saldos, setup_saldos):
    client = APIClient()
    client.force_authenticate(user=usuario_import_saldos)
    bodega_id = setup_saldos["bodega"].id
    response = client.get(f"{BASE}/plantilla-excel/", {"bodega_id": bodega_id})
    assert response.status_code == 200
    assert response["Content-Type"].startswith(
        "application/vnd.openxmlformats-officedocument"
    )
    assert response.content[:2] == b"PK"


def test_api_importar_sin_permiso_403(setup_saldos, periodo_abierto):
    user = UserFactory()
    ctx = setup_saldos
    excel = _excel_bytes(
        [[ctx["producto"].referencia or "", ctx["producto"].descripcion, "Und", 1, 1]]
    )
    uploaded = SimpleUploadedFile("saldos.xlsx", excel)
    client = APIClient()
    client.force_authenticate(user=user)
    response = client.post(
        f"{BASE}/importar/",
        {
            "archivo": uploaded,
            "bodega_id": ctx["bodega"].id,
            "fecha_corte": "31/10/2026",
            "modo": MODO_PRIMERA_CARGA,
        },
        format="multipart",
    )
    assert response.status_code == 403


def test_api_contexto_bodega_requiere_bodega_id(usuario_import_saldos):
    client = APIClient()
    client.force_authenticate(user=usuario_import_saldos)
    response = client.get(f"{BASE}/contexto-bodega/")
    assert response.status_code == 400
