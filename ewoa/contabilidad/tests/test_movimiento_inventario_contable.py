"""Helpers movimiento E/S + kits producción."""

from decimal import Decimal

import pytest

from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.motor_reglas_contables.movimiento_inventario_contable import (
    aplica_ingreso_impuestos_linea,
    aplica_inventario_costo_linea_kit,
    clase_parametrizacion_tipo_inventario,
    documento_movimiento_solo_inventario,
    tercero_id_fallback_nit_empresa,
)
from ewoa.common.tests.factories import TerceroFactory
from ewoa.users.tests.factories import UserFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import OrigenChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA
MOV = TipoDocumentoConstants.CLASE_MOVIMIENTO


@pytest.mark.django_db
def test_documento_movimiento_solo_inventario_sin_forma_pago():
    tipo = TipoDocumentoFactory(
        clase_documento=MOV,
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, forma_de_pago=None)
    assert documento_movimiento_solo_inventario(doc) is True


@pytest.mark.django_db
def test_clase_parametrizacion_movimiento_entrada_hereda_fc():
    tipo = TipoDocumentoFactory(
        clase_documento=MOV,
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
    )
    assert clase_parametrizacion_tipo_inventario(tipo) == FC


@pytest.mark.django_db
def test_clase_parametrizacion_movimiento_salida_hereda_fv():
    tipo = TipoDocumentoFactory(
        clase_documento=MOV,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
    )
    assert clase_parametrizacion_tipo_inventario(tipo) == FV


@pytest.mark.django_db
def test_kit_produccion_entrada_aplica_inventario_en_linea_kit():
    tipo_conk = TipoDocumentoFactory(
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=MOV,
    )
    tipo_prod = TipoDocumentoFactory(
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        clase_documento=MOV,
        kit_generar_consumo=True,
        kit_tipo_documento=tipo_conk,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_prod,
        forma_de_pago=None,
    )
    doc.documento_consumo_kit_id = 999
    kit = ProductoFactory(es_kit=True)
    item = DocumentoItemFactory(documento=doc, producto=kit, cantidad=Decimal("1"))
    assert aplica_inventario_costo_linea_kit(doc, item) is True
    assert aplica_ingreso_impuestos_linea(doc, item) is False


@pytest.mark.django_db
def test_kit_fv_con_conk_no_aplica_inventario_en_linea_kit():
    tipo_conk = TipoDocumentoFactory(
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=MOV,
    )
    tipo_fv = TipoDocumentoFactory(
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=FV,
        kit_generar_consumo=True,
        kit_tipo_documento=tipo_conk,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo_fv)
    doc.documento_consumo_kit_id = 999
    kit = ProductoFactory(es_kit=True)
    item = DocumentoItemFactory(documento=doc, producto=kit, cantidad=Decimal("1"))
    assert aplica_inventario_costo_linea_kit(doc, item) is False
    assert aplica_ingreso_impuestos_linea(doc, item) is True


@pytest.mark.django_db
def test_tercero_fallback_nit_empresa_sin_cabecera(monkeypatch):
    tercero = TerceroFactory(identificacion="900317001", activo=True)
    user = UserFactory()
    user.empresa_id = 317
    tipo = TipoDocumentoFactory(
        clase_documento=MOV,
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        forma_de_pago=None,
        tercero=None,
        usuario=user,
    )

    class _Empresa:
        nit = "900317001"

    class _Mgr:
        def using(self, _alias):
            return self

        def filter(self, **_kw):
            return self

        def only(self, *_f):
            return self

        def first(self):
            return _Empresa()

    class _SuscriptorEmpresa:
        objects = _Mgr()

    monkeypatch.setattr(
        "ewoa.core.models.suscriptor.SuscriptorEmpresa",
        _SuscriptorEmpresa,
    )

    assert tercero_id_fallback_nit_empresa(doc) == tercero.pk
