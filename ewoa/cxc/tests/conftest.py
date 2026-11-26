"""Fixtures compartidas para tests CxC.

Con ``ADMIN_DATABASE_URL`` (p. ej. ``testing.local.yml``) el arranque del contenedor
omite ``instalar_trigger_*`` en la BD default; sin triggers, ``inm_documento_cxc.saldo``
no se actualiza al insertar en ``ccm_recibo_factura_pagada``.

IMPORTANTE: no definir aquí un fixture llamado ``django_db_setup``: pytest-django ya
expone ese nombre; redefinirlo rompe toda la suite. Se usa un fixture ``autouse`` con
otro nombre que **depende** de ``django_db_setup`` (patrón de
``test_verificacion_totales_documentos``).
"""

import pytest
from django.core.management import call_command


@pytest.fixture(scope="session", autouse=True)
def _instalar_triggers_sql_cxc_sesion(
    django_db_setup, django_db_blocker
):  # pylint: disable=unused-argument
    """Tras el ``django_db_setup`` de pytest-django, aplica SQL de saldos CxC en esta carpeta de tests."""
    with django_db_blocker.unblock():
        call_command("instalar_trigger_verificar_totales", verbosity=0)
        call_command("instalar_trigger_saldos_cxc", verbosity=0)
        call_command("instalar_trigger_verificar_saldos_cxc", verbosity=0)


# --- Extracto bancario ---

from io import BytesIO

from openpyxl import Workbook

from ewoa.common.tests.factories import TerceroFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja, DocumentoCxc, SaldoCxc
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def grant_cxc_perm(user, codename: str, model: str = "recibocaja") -> None:
    from django.contrib.auth.models import Permission

    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxc",
        content_type__model=model,
    )
    user.user_permissions.add(perm)


def user_con_empresa():
    return UserFactory()


@pytest.fixture
def extracto_db_alias(monkeypatch):
    """Fuerza BD ``default`` en servicios extracto y recibos (evita tenant real en tests)."""
    from ewoa.cxc.services.extracto_bancario_service import ExtractoBancarioCxcService

    monkeypatch.setattr(
        ExtractoBancarioCxcService,
        "_resolver_db_alias",
        classmethod(lambda cls, user: "default"),
    )
    monkeypatch.setattr(
        "ewoa.cxc.services.extracto_bancario_service.get_company_db_name",
        lambda _eid: "default",
    )
    monkeypatch.setattr(
        "ewoa.core.tenant_transaction.get_company_db_name",
        lambda _eid: "default",
    )


def excel_bytes(rows):
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class FakeUpload:
    def __init__(self, name: str, content: bytes | None = None):
        self.name = name
        self._content = content
        self._buf = BytesIO(content) if content else None

    @property
    def size(self) -> int:
        return len(self._content) if self._content else 0

    def read(self):
        if self._buf is None:
            return b""
        return self._buf.read()

    def seek(self, pos):
        if self._buf is not None:
            self._buf.seek(pos)


def fake_excel_file(rows, name="extracto.xlsx") -> FakeUpload:
    return FakeUpload(name, excel_bytes(rows).read())


def crear_factura_cxc_pendiente(
    *,
    fecha,
    saldo,
    prefijo: str = "FV",
    numero: int = 1,
    tercero=None,
):
    from decimal import Decimal

    tercero = tercero or TerceroFactory(activo=True)
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )
    forma = FormaDePagoFactory()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=fecha,
        prefijo=prefijo,
        numero_documento=numero,
        anulado=False,
        factura_origen_id=None,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=fecha,
        valor_factura=saldo,
        saldo=saldo,
    )
    SaldoCxc.objects.update_or_create(
        anio=fecha.year,
        mes=fecha.month,
        documento=doc,
        defaults={"saldo": saldo},
    )
    return doc, doc_cxc


@pytest.fixture
def forma_pago_ventas_activa(db):
    from ewoa.inventory.tests.factories import FormaDePagoFactory

    return FormaDePagoFactory(activo=True, para_ventas=True)


@pytest.fixture
def cuenta_bancaria_activa(db):
    banco = BancoCaja.objects.create(descripcion="Banco test", activo=True)
    return CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="123",
        activo=True,
    )


@pytest.fixture
def bodega_activa(db):
    from ewoa.inventory.tests.factories import BodegaFactory

    return BodegaFactory(activo=True)
