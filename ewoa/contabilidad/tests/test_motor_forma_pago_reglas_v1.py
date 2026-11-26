"""Pruebas motor de reglas forma de pago v1 (FV / FC, pago único y múltiple)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    generar_lineas_forma_pago,
    resolver_aplicaciones_forma_pago,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    producto_servicio_sin_inventario,
)
from ewoa.contabilidad.tests.factories import FormaPagoCuentaContableFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import DocumentoPago, EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _cuenta_detalle(**kwargs):
    return cuenta_detalle_contabilidad(**kwargs)


def _documento_base(
    *,
    clase_documento: int,
    cab_req_forma_pago: int,
    total: Decimal = Decimal("1000"),
):
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, prefijo="FV")
    tipo_doc = TipoDocumentoFactory(
        clase_documento=clase_documento,
        cab_req_forma_pago=cab_req_forma_pago,
        activo=True,
    )
    producto, tarifa_iva = producto_servicio_sin_inventario()
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=producto.tipo_inventario,
        clase_documento=clase_documento,
        tarifa_iva=tarifa_iva,
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=total,
        usuario=user,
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
        precio_unitario=float(total),
        tot_base=total,
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa_iva,
        tot_gran_total=total,
    )
    return doc, user


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestFormaPagoReglasV1:
    def test_pago_unico_fv_usa_cabecera_y_total_documento(self):
        doc, _ = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = _cuenta_detalle(cuenta_contable=f"1305{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma
        doc.save(update_fields=["forma_de_pago"])

        aplicaciones = resolver_aplicaciones_forma_pago(doc)
        assert len(aplicaciones) == 1
        assert aplicaciones[0].forma_pago_id == forma.id
        assert aplicaciones[0].valor == Decimal("1000")
        assert aplicaciones[0].documento_pago_id is None

        lineas_fp = generar_lineas_forma_pago(doc)
        assert len(lineas_fp) == 1
        assert lineas_fp[0].debito_credito == DebitoCreditoChoices.DEBITO
        assert lineas_fp[0].valor_movimiento == Decimal("1000")

    def test_pago_unico_fv_prioriza_pagos_registrados(self):
        doc, user = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        forma_cabecera = FormaDePagoFactory(activo=True)
        forma_real = FormaDePagoFactory(activo=True)
        cuenta = _cuenta_detalle(cuenta_contable=f"1306{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma_cabecera,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=cuenta,
        )
        FormaPagoCuentaContableFactory(
            forma_pago=forma_real,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma_cabecera
        doc.save(update_fields=["forma_de_pago"])
        pago = DocumentoPago.objects.create(
            documento=doc,
            forma_pago=forma_real,
            valor_pago=Decimal("1000"),
            usuario=user,
        )

        aplicaciones = resolver_aplicaciones_forma_pago(doc)
        assert len(aplicaciones) == 1
        assert aplicaciones[0].forma_pago_id == forma_real.id
        assert aplicaciones[0].documento_pago_id == pago.id

    def test_pago_multiple_fv_genera_una_linea_por_pago(self):
        doc, user = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        forma_a = FormaDePagoFactory(activo=True)
        forma_b = FormaDePagoFactory(activo=True)
        cuenta_a = _cuenta_detalle(cuenta_contable=f"1110{uuid4().hex[:4]}")
        cuenta_b = _cuenta_detalle(cuenta_contable=f"1105{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma_a,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=cuenta_a,
        )
        FormaPagoCuentaContableFactory(
            forma_pago=forma_b,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=cuenta_b,
        )
        pago_a = DocumentoPago.objects.create(
            documento=doc,
            forma_pago=forma_a,
            valor_pago=Decimal("600"),
            usuario=user,
        )
        DocumentoPago.objects.create(
            documento=doc,
            forma_pago=forma_b,
            valor_pago=Decimal("400"),
            usuario=user,
        )

        lineas_fp = generar_lineas_forma_pago(doc)
        assert len(lineas_fp) == 2
        valores = sorted(l.valor_movimiento for l in lineas_fp)
        assert valores == [Decimal("400"), Decimal("600")]
        assert lineas_fp[0].debito_credito == DebitoCreditoChoices.DEBITO
        assert any(l.documento_pago_id == pago_a.id for l in lineas_fp)

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert len(lineas) == 3
        debitos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "D")
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "C")
        assert debitos == creditos == Decimal("1000")

    def test_fc_usa_naturaleza_credito_en_cuenta_forma_pago(self):
        doc, _ = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = _cuenta_detalle(cuenta_contable=f"2205{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma
        doc.save(update_fields=["forma_de_pago"])

        lineas_fp = generar_lineas_forma_pago(doc)
        assert lineas_fp[0].debito_credito == DebitoCreditoChoices.CREDITO

    def test_nc_fv_invierte_naturaleza_y_hereda_cuenta_fv(self):
        """NC venta: misma cuenta FV, naturaleza invertida (D→C)."""
        doc, _ = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = _cuenta_detalle(cuenta_contable=f"1305{uuid4().hex[:4]}")
        # Solo parametrización FV (no hay fila NC).
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma
        doc.save(update_fields=["forma_de_pago"])

        lineas_fp = generar_lineas_forma_pago(doc)
        assert len(lineas_fp) == 1
        assert lineas_fp[0].cuenta_contable_id == cuenta.id
        assert lineas_fp[0].debito_credito == DebitoCreditoChoices.CREDITO

    def test_nd_fv_repite_naturaleza_y_hereda_cuenta_fv(self):
        """ND venta: misma cuenta FV, misma naturaleza (D)."""
        doc, _ = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = _cuenta_detalle(cuenta_contable=f"1305{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma
        doc.save(update_fields=["forma_de_pago"])

        lineas_fp = generar_lineas_forma_pago(doc)
        assert lineas_fp[0].cuenta_contable_id == cuenta.id
        assert lineas_fp[0].debito_credito == DebitoCreditoChoices.DEBITO

    def test_nc_fc_invierte_naturaleza_y_hereda_cuenta_fc(self):
        """NC compra: misma cuenta FC, naturaleza invertida (C→D)."""
        doc, _ = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = _cuenta_detalle(cuenta_contable=f"2205{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma
        doc.save(update_fields=["forma_de_pago"])

        lineas_fp = generar_lineas_forma_pago(doc)
        assert lineas_fp[0].cuenta_contable_id == cuenta.id
        assert lineas_fp[0].debito_credito == DebitoCreditoChoices.DEBITO

    def test_nd_fc_repite_naturaleza_y_hereda_cuenta_fc(self):
        """ND compra: misma cuenta FC, misma naturaleza (C)."""
        doc, _ = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        forma = FormaDePagoFactory(activo=True)
        cuenta = _cuenta_detalle(cuenta_contable=f"2205{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma
        doc.save(update_fields=["forma_de_pago"])

        lineas_fp = generar_lineas_forma_pago(doc)
        assert lineas_fp[0].cuenta_contable_id == cuenta.id
        assert lineas_fp[0].debito_credito == DebitoCreditoChoices.CREDITO

    def test_sin_parametrizacion_lanza_fppuc_003(self):
        doc, _ = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        doc.forma_de_pago = FormaDePagoFactory(activo=True)
        doc.save(update_fields=["forma_de_pago"])

        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            generar_lineas_forma_pago(doc)
        assert exc.value.code == "CTBEVT_002"
        assert "Formas de pago / PUC" in exc.value.message

    def test_pago_multiple_suma_distinta_al_total_falla(self):
        doc, user = _documento_base(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=_cuenta_detalle(),
        )
        DocumentoPago.objects.create(
            documento=doc,
            forma_pago=forma,
            valor_pago=Decimal("500"),
            usuario=user,
        )

        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            resolver_aplicaciones_forma_pago(doc)
        assert exc.value.code == "CTBEVT_011"
