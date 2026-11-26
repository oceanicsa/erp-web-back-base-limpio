from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.cxc.models import DocumentoCxc
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.errores import ErrorScopeFaltante
from ewoa.mcp.tools.cartera import ConsultarCartera
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_cartera():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:cartera:read", "erp:terceros:read"}),
        jti="j-1",
    )


def _crear_documento_cxc(tercero, saldo: str):
    documento = DocumentoFactory(
        tercero=tercero,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        fecha=date(2026, 7, 1),
    )
    DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 8, 15),
        valor_factura=Decimal(saldo),
        saldo=Decimal(saldo),
    )
    return documento


def test_consultar_cartera_por_tercero(contexto_cartera):
    tercero = TerceroFactory(descripcion="Cliente Deudor", es_cliente=True)
    _crear_documento_cxc(tercero, "1500000")

    salida = ConsultarCartera().ejecutar({"tercero_id": tercero.id}, contexto_cartera)

    assert salida["datos"]["saldo_total"] == 1500000.0
    assert len(salida["datos"]["facturas_pendientes"]) == 1


def test_lista_clientes_con_saldo_minimo(contexto_cartera):
    tercero = TerceroFactory(descripcion="Cliente Alto Saldo", es_cliente=True)
    _crear_documento_cxc(tercero, "6000000")

    salida = ConsultarCartera().ejecutar({"saldo_minimo": 5000000}, contexto_cartera)

    assert len(salida["datos"]["terceros"]) == 1
    assert salida["datos"]["terceros"][0]["saldo_total"] == 6000000.0


def test_consultar_cartera_exige_ambos_scopes():
    admin = AdminFactory()
    contexto = McpExecutionContext(
        usuario=admin,
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:cartera:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorScopeFaltante):
        ConsultarCartera().ejecutar({"saldo_minimo": 0}, contexto)


def test_scopes_necesarios_incluye_terceros_y_cartera():
    assert ConsultarCartera().scopes_necesarios() == (
        "erp:cartera:read",
        "erp:terceros:read",
    )
