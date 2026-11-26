"""Tests — generación Separado → Factura de venta."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_generacion import (
    DocumentoGeneracionConversionInvalidaError,
)
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoSeparadoChoices,
)
from ewoa.inventory.models.separado import (
    DocumentoInventarioCompromiso,
    DocumentoSeparadoAbono,
)
from ewoa.inventory.tests.factories import FormaDePagoFactory
from ewoa.users.tests.factories import UserFactory
from ewoa.inventory.models.tipo_documento import TipoDocumentoConsecutivo
from ewoa.inventory.services.documento_generacion_service import (
    DocumentoGeneracionService,
)
from ewoa.inventory.services.separado_inventario_service import (
    SeparadoInventarioService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
)
from ewoa.inventory.tests.separado_test_utils import (
    ESTADO_COMPROMISO_CONSUMIDO,
    desactivar_validacion_existencias,
    saldo_fisico,
    tipo_separado,
)

pytestmark = pytest.mark.django_db


def _periodo():
    return PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)


def _tipo_fv():
    from ewoa.inventory.tests.factories import TipoDocumentoFactory

    return TipoDocumentoFactory(
        codigo=f"FV{uuid4().hex[:6].upper()}",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        afecta_inventario=False,
        es_documento_electronico=False,
        cab_req_forma_pago=TipoDocumentoConstants.CAB_REQ_NO,
    )


def _separado_completado(ctx):
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        tercero=ctx["tercero"],
        fecha=date(2024, 6, 15),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_separado=EstadoSeparadoChoices.COMPLETADO,
        tot_gran_total=Decimal("1000"),
    )
    it = DocumentoItemFactory(
        documento=sep,
        producto=ctx["producto"],
        bodega=ctx["bodega"],
        cantidad=Decimal("1"),
        precio_unitario=Decimal("1000"),
    )
    desactivar_validacion_existencias()
    saldo_fisico(sep, ctx["bodega"], ctx["producto"], "5")
    SeparadoInventarioService.comprometer_documento_cerrado(sep)
    DocumentoSeparadoAbono.objects.create(
        documento=sep,
        forma_pago=FormaDePagoFactory(activo=True),
        valor=Decimal("1000"),
        numero_recibo="RC-GEN",
        usuario=UserFactory(),
    )
    return sep, it


@pytest.fixture
def ctx():
    _periodo()
    return {
        "tercero": TerceroFactory(identificacion="800999888"),
        "bodega": BodegaFactory(activo=True),
        "producto": ProductoFactory(activo=True, maneja_existencias=False),
    }


def test_generar_separado_activo_falla(admin, ctx):
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        tercero=ctx["tercero"],
        fecha=date(2024, 6, 15),
        estado_separado=EstadoSeparadoChoices.ACTIVO,
    )
    it = DocumentoItemFactory(
        documento=sep,
        producto=ctx["producto"],
        bodega=ctx["bodega"],
        cantidad=Decimal("1"),
    )
    tipo_fv = _tipo_fv()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo_fv,
        bodega=ctx["bodega"],
        consecutivo=1,
    )
    with pytest.raises(DocumentoGeneracionConversionInvalidaError):
        DocumentoGeneracionService.generar(
            admin,
            {
                "documento_origen_id": sep.id,
                "bodega_id": ctx["bodega"].id,
                "crear_nuevo": True,
                "tipo_documento_destino_id": tipo_fv.id,
                "prefijo": ctx["bodega"].prefijo,
                "fecha": "2024-06-15",
                "items": [
                    {
                        "item_origen_id": it.id,
                        "cantidad_a_procesar": Decimal("1"),
                    }
                ],
            },
        )


def test_generar_separado_completado_marca_facturado_y_consume_compromiso(admin, ctx):
    sep, it = _separado_completado(ctx)
    tipo_fv = _tipo_fv()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo_fv,
        bodega=ctx["bodega"],
        consecutivo=1,
    )
    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": sep.id,
            "bodega_id": ctx["bodega"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": tipo_fv.id,
            "prefijo": ctx["bodega"].prefijo,
            "fecha": "2024-06-15",
            "items": [
                {
                    "item_origen_id": it.id,
                    "cantidad_a_procesar": Decimal("1"),
                }
            ],
        },
    )
    sep.refresh_from_db()
    assert sep.estado_separado == EstadoSeparadoChoices.FACTURADO
    assert (
        sep.documento_factura_separado_id == result["data"]["documento_destino"]["id"]
    )
    from ewoa.inventory.models.documentos import Documento

    dest = Documento.objects.get(pk=result["data"]["documento_destino"]["id"])
    assert dest.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA
    compromiso = DocumentoInventarioCompromiso.objects.get(documento_item_id=it.id)
    assert compromiso.estado == ESTADO_COMPROMISO_CONSUMIDO
