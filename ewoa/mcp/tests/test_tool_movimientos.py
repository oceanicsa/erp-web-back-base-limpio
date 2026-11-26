from datetime import date

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.tools.movimientos import ConsultarFacturas
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_admin():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:movimientos:read"}),
        jti="j-1",
    )


@pytest.fixture
def tipo_factura_venta():
    return TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )


def test_lista_facturas_de_venta(contexto_admin, tipo_factura_venta):
    tercero = TerceroFactory(
        nombre_1="Cliente",
        nombre_2="",
        apellido_1="Factura",
        apellido_2="",
        descripcion="Cliente Factura",
    )
    DocumentoFactory(
        tipo_de_documento=tipo_factura_venta,
        tercero=tercero,
        prefijo="FV",
        numero_documento=100,
        fecha=date(2026, 8, 1),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        anulado=False,
    )

    salida = ConsultarFacturas().ejecutar(
        {
            "clase": "venta",
            "fecha_desde": "2026-08-01",
            "fecha_hasta": "2026-08-31",
        },
        contexto_admin,
    )

    assert len(salida["datos"]["facturas"]) == 1
    assert salida["datos"]["facturas"][0]["prefijo"] == "FV"
    assert salida["datos"]["facturas"][0]["tercero"] == tercero.descripcion
    assert salida["datos"]["totales"]["cantidad"] == 1


def test_excluye_documentos_en_edicion(contexto_admin, tipo_factura_venta):
    DocumentoFactory(
        tipo_de_documento=tipo_factura_venta,
        fecha=date(2026, 8, 5),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
    )

    salida = ConsultarFacturas().ejecutar(
        {
            "fecha_desde": "2026-08-01",
            "fecha_hasta": "2026-08-31",
        },
        contexto_admin,
    )

    assert salida["datos"]["facturas"] == []
