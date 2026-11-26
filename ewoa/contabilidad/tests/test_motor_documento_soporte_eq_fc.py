"""Motor — Documento Soporte hereda cuentas/naturaleza de Factura Compra."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    generar_lineas_forma_pago,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
    generar_lineas_terceros_retenciones,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    tarifa_iva_sin_impuesto,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    TipoInventarioRetencionCuentaContableFactory,
)
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DianTarifaIvaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
DS = TipoDocumentoConstants.CLASE_DOC_SOPORTE
NA_DS = TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE
C = DebitoCreditoChoices.CREDITO
D = DebitoCreditoChoices.DEBITO


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _lineas_capa(lineas, subcapa: str):
    return [
        l
        for l in lineas
        if (l.regla_motor or {}).get("capa") == "tipo_inventario"
        and (l.regla_motor or {}).get("subcapa") == subcapa
    ]


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestDocumentoSoporteFormaPago:
    def test_ds_hereda_cuenta_y_naturaleza_fc(self):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            clase_documento=DS,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = cuenta_detalle_contabilidad(cuenta_contable=f"2205{uuid4().hex[:4]}")
        # Solo parametrización FC (no hay fila DS).
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=FC,
            cuenta_contable=cuenta,
        )
        user = UserFactory(is_superuser=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            forma_de_pago=forma,
            fecha=date(2026, 6, 15),
            tercero=TerceroFactory(activo=True),
            tot_gran_total=Decimal("500"),
            usuario=user,
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        lineas = generar_lineas_forma_pago(doc)
        assert len(lineas) == 1
        assert lineas[0].cuenta_contable_id == cuenta.id
        assert lineas[0].debito_credito == C

    def test_nota_ajuste_ds_invierte_naturaleza_hereda_fc(self):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            clase_documento=NA_DS,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = cuenta_detalle_contabilidad(cuenta_contable=f"2205{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=FC,
            cuenta_contable=cuenta,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            forma_de_pago=forma,
            fecha=date(2026, 6, 15),
            tercero=TerceroFactory(activo=True),
            tot_gran_total=Decimal("500"),
            usuario=UserFactory(is_superuser=True),
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        lineas = generar_lineas_forma_pago(doc)
        assert lineas[0].cuenta_contable_id == cuenta.id
        assert lineas[0].debito_credito == D


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestDocumentoSoporteRetencion:
    def test_ds_hereda_cuenta_retencion_fc_naturaleza_credito(self):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True, prefijo="DS")
        tipo_doc = TipoDocumentoFactory(clase_documento=DS, activo=True)
        tipo_inv = TipoDeInventarioFactory(
            activo=True,
            es_servicio=True,
            controla_inventario=False,
            concepto_compra=ConceptoCompraChoices.COMPRAS,
        )
        tarifa = tarifa_iva_sin_impuesto()
        cuenta_rf = cuenta_detalle_contabilidad(
            cuenta_contable=f"2365{uuid4().hex[:2]}"
        )
        parametrizar_tipo_inventario_contabilidad(
            tipo_inventario=tipo_inv,
            clase_documento=FC,
            tarifa_iva=tarifa,
        )
        producto = ProductoFactory(activo=True, tipo_inventario=tipo_inv)
        TipoInventarioRetencionCuentaContableFactory(
            grupo=producto.grupo,
            clase_documento=FC,
            cuenta_retefuente_declarante=cuenta_rf,
            cuenta_retefuente_no_declarante=cuenta_rf,
            cuenta_reteica_declarante=cuenta_rf,
            cuenta_reteica_no_declarante=cuenta_rf,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=FC,
            cuenta_contable=cuenta_detalle_contabilidad(
                cuenta_contable=f"2205{uuid4().hex[:4]}"
            ),
        )
        tercero = TerceroFactory(activo=True, es_declarante=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            forma_de_pago=forma,
            prefijo=bodega.prefijo,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            tot_gran_total=Decimal("1000"),
            tot_valor_retefuente=Decimal("50"),
            tipo_operacion=ConceptoCompraChoices.COMPRAS,
            usuario=UserFactory(is_superuser=True),
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        DocumentoItemFactory(
            documento=doc,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=tercero,
            cantidad=1,
            costo_unitario=0,
            precio_unitario=1000.0,
            tot_base=Decimal("1000"),
            tot_valor_iva=Decimal("0"),
            impuesto_iva=tarifa,
            tot_gran_total=Decimal("1000"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        assert len(resultado.lineas) == 1
        assert resultado.lineas[0].cuenta_contable_id == cuenta_rf.id
        assert resultado.lineas[0].debito_credito == C


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestDocumentoSoporteTipoInventario:
    def test_ds_hereda_proceso_e_iva_de_fc(self):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        suf = uuid4().hex[:4]
        bodega = BodegaFactory(activo=True, prefijo=f"D{suf}"[:5])
        tipo_doc = TipoDocumentoFactory(
            clase_documento=DS,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_inv = TipoDeInventarioFactory(
            activo=True,
            es_servicio=True,
            controla_inventario=False,
            descripcion=f"Srv DS {suf}",
        )
        tarifa = DianTarifaIvaFactory(
            porcentaje=Decimal("19"),
            exento=False,
            excluido=False,
            activo=True,
        )
        producto = ProductoFactory(
            activo=True,
            tipo_inventario=tipo_inv,
            tarifa_iva=tarifa,
        )
        cuenta_proceso = cuenta_detalle_contabilidad(cuenta_contable=f"6135{suf}")
        registro, _ = parametrizar_tipo_inventario_contabilidad(
            tipo_inventario=tipo_inv,
            clase_documento=FC,
            tarifa_iva=tarifa,
            cuenta_proceso=cuenta_proceso,
        )
        cuenta_iva = registro.tarifas_iva.first().cuenta_contable_iva
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=FC,
            cuenta_contable=cuenta_detalle_contabilidad(
                cuenta_contable=f"2205{uuid4().hex[:4]}"
            ),
        )
        tercero = TerceroFactory(activo=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            forma_de_pago=forma,
            prefijo=bodega.prefijo,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            tot_gran_total=Decimal("1190"),
            usuario=UserFactory(is_superuser=True),
            anulado=False,
        )
        DocumentoItemFactory(
            documento=doc,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=tercero,
            cantidad=1,
            costo_unitario=0,
            precio_unitario=1000.0,
            tot_base=Decimal("1000"),
            tot_valor_iva=Decimal("190"),
            impuesto_iva=tarifa,
            tot_gran_total=Decimal("1190"),
            ibua_valor=Decimal("0"),
            icui_valor=Decimal("0"),
            licor_valor=Decimal("0"),
            cigarrillo_valor=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        iva = _lineas_capa(lineas, "iva")
        assert base[0].cuenta_contable_id == cuenta_proceso.id
        assert base[0].debito_credito == D  # misma naturaleza FC
        assert iva[0].cuenta_contable_id == cuenta_iva.id
        assert iva[0].debito_credito == D

    def test_ds_con_inventario_omite_capas_inventario_como_fc(self):
        """DS = FC: con controla_inventario no asienta inventario/costo (va en proceso)."""
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        suf = uuid4().hex[:4]
        bodega = BodegaFactory(activo=True, prefijo=f"I{suf}"[:5])
        tipo_doc = TipoDocumentoFactory(
            clase_documento=DS,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_inv = TipoDeInventarioFactory(
            activo=True,
            es_servicio=False,
            controla_inventario=True,
            descripcion=f"Merc DS {suf}",
        )
        tarifa = tarifa_iva_sin_impuesto()
        producto = ProductoFactory(
            activo=True,
            tipo_inventario=tipo_inv,
            tarifa_iva=tarifa,
        )
        cuenta_proceso = cuenta_detalle_contabilidad(cuenta_contable=f"1435{suf}")
        cuenta_inv = cuenta_detalle_contabilidad(cuenta_contable=f"1436{suf}")
        cuenta_costo = cuenta_detalle_contabilidad(cuenta_contable=f"6135{suf}")
        parametrizar_tipo_inventario_contabilidad(
            tipo_inventario=tipo_inv,
            clase_documento=FC,
            tarifa_iva=tarifa,
            cuenta_proceso=cuenta_proceso,
            cuenta_inventario=cuenta_inv,
            cuenta_costo=cuenta_costo,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=FC,
            cuenta_contable=cuenta_detalle_contabilidad(
                cuenta_contable=f"2205{uuid4().hex[:4]}"
            ),
        )
        tercero = TerceroFactory(activo=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            forma_de_pago=forma,
            prefijo=bodega.prefijo,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            tot_gran_total=Decimal("1000"),
            usuario=UserFactory(is_superuser=True),
            anulado=False,
        )
        DocumentoItemFactory(
            documento=doc,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=tercero,
            cantidad=2,
            costo_unitario=100,
            precio_unitario=500.0,
            tot_base=Decimal("1000"),
            tot_valor_iva=Decimal("0"),
            impuesto_iva=tarifa,
            tot_gran_total=Decimal("1000"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert _lineas_capa(lineas, "inventario") == []
        assert _lineas_capa(lineas, "costo") == []
        base = _lineas_capa(lineas, "base")
        assert len(base) == 1
        assert base[0].cuenta_contable_id == cuenta_proceso.id
