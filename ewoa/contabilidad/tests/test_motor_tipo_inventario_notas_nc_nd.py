"""
Motor tipo inventario — herencia NC/ND, impuestos, inventario/costo y puente ingreso.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
)
from ewoa.contabilidad.tests.factories import FormaPagoCuentaContableFactory
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices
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

FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA
FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
NC_FV = TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
ND_FV = TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA
NC_FC = TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA
ND_FC = TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA
D = DebitoCreditoChoices.DEBITO
C = DebitoCreditoChoices.CREDITO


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


def _doc_servicio_nota(
    *,
    clase_documento: int,
    tot_base: Decimal = Decimal("1000"),
    tot_iva: Decimal = Decimal("190"),
    con_puente: bool = True,
    con_cuenta_descuentos: bool = False,
    tipo_inventario=None,
    cuenta_devoluciones_tarifa=None,
):
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(activo=True, prefijo=f"N{suf}"[:5])
    tipo_doc = TipoDocumentoFactory(
        clase_documento=clase_documento,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_inv = tipo_inventario or TipoDeInventarioFactory(
        activo=True,
        es_servicio=True,
        controla_inventario=False,
        tipo_inventario=TipoInventarioClasificacionChoices.SERVICIO,
        descripcion=f"Srv nota {uuid4().hex[:6]}",
    )
    tarifa_iva = DianTarifaIvaFactory(
        porcentaje=Decimal("19"),
        exento=False,
        excluido=False,
        activo=True,
    )
    producto = ProductoFactory(
        activo=True,
        tipo_inventario=tipo_inv,
        tarifa_iva=tarifa_iva,
        codigo=f"SN{uuid4().hex[:8]}",
    )
    cuenta_proceso = cuenta_detalle_contabilidad(cuenta_contable=f"4135{suf}")
    cuenta_puente = (
        cuenta_detalle_contabilidad(cuenta_contable=f"4175{suf}")
        if con_puente
        else None
    )
    cuenta_descuentos = (
        cuenta_detalle_contabilidad(cuenta_contable=f"4170{suf}")
        if con_cuenta_descuentos
        else None
    )
    registro, _ = parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=FV if clase_documento in (NC_FV, ND_FV, FV) else FC,
        tarifa_iva=tarifa_iva,
        cuenta_proceso=cuenta_proceso,
        cuenta_devoluciones_descuentos=cuenta_puente,
        cuenta_descuentos=cuenta_descuentos,
        cuenta_devoluciones_tarifa=cuenta_devoluciones_tarifa,
    )
    # Asegura IVA en tarifa row (factory ya crea; relee ids)
    tarifa_row = registro.tarifas_iva.first()
    cuenta_iva = tarifa_row.cuenta_contable_iva

    forma = FormaDePagoFactory(activo=True)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=FV if clase_documento in (NC_FV, ND_FV, FV) else FC,
        cuenta_contable=cuenta_detalle_contabilidad(
            cuenta_contable=f"1305{uuid4().hex[:4]}"
        ),
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)
    total = tot_base + tot_iva
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=total,
        usuario=user,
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
        precio_unitario=float(tot_base),
        tot_base=tot_base,
        tot_valor_iva=tot_iva,
        impuesto_iva=tarifa_iva,
        tot_gran_total=total,
    )
    return doc, cuenta_proceso, cuenta_puente, cuenta_iva, cuenta_descuentos


def _doc_mercancia_nota(
    *,
    clase_documento: int,
    costo_unitario: Decimal = Decimal("400"),
    cantidad: Decimal = Decimal("2"),
):
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(activo=True, prefijo=f"M{suf}"[:5])
    tipo_doc = TipoDocumentoFactory(
        clase_documento=clase_documento,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_inv = TipoDeInventarioFactory(
        activo=True,
        es_servicio=False,
        controla_inventario=True,
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
        descripcion=f"Merc nota {uuid4().hex[:6]}",
    )
    tarifa_iva = DianTarifaIvaFactory(
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
        activo=True,
    )
    producto = ProductoFactory(
        activo=True,
        tipo_inventario=tipo_inv,
        tarifa_iva=tarifa_iva,
        codigo=f"MN{uuid4().hex[:8]}",
    )
    cuenta_proceso = cuenta_detalle_contabilidad(cuenta_contable=f"4135{suf}")
    cuenta_puente = cuenta_detalle_contabilidad(cuenta_contable=f"4175{suf}")
    registro, _ = parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=FV,
        tarifa_iva=tarifa_iva,
        cuenta_proceso=cuenta_proceso,
        cuenta_devoluciones_descuentos=cuenta_puente,
    )
    tarifa_row = registro.tarifas_iva.first()
    forma = FormaDePagoFactory(activo=True)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=FV,
        cuenta_contable=cuenta_detalle_contabilidad(
            cuenta_contable=f"1305{uuid4().hex[:4]}"
        ),
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)
    base = Decimal("1000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=base,
        usuario=user,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=producto,
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=tercero,
        cantidad=cantidad,
        costo_unitario=float(costo_unitario),
        precio_unitario=float(base),
        tot_base=base,
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa_iva,
        tot_gran_total=base,
        ibua_valor=Decimal("0"),
        icui_valor=Decimal("0"),
        licor_valor=Decimal("0"),
        cigarrillo_valor=Decimal("0"),
        tot_valor_inc=Decimal("0"),
    )
    return (
        doc,
        cuenta_proceso,
        cuenta_puente,
        tarifa_row.cuenta_contable_inventario,
        tarifa_row.cuenta_contable_costo,
    )


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorTipoInventarioNotasServicio:
    def test_nc_fv_base_usa_puente_y_invierte_naturaleza(self):
        """
        NC venta: base → puente (no 4135); naturaleza D (invierte C de FV).
        """
        doc, cuenta_proceso, cuenta_puente, cuenta_iva, _ = _doc_servicio_nota(
            clase_documento=NC_FV
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        iva = _lineas_capa(lineas, "iva")
        assert len(base) == 1
        assert base[0].cuenta_contable_id == cuenta_puente.id
        assert base[0].cuenta_contable_id != cuenta_proceso.id
        assert base[0].debito_credito == D
        assert len(iva) == 1
        assert iva[0].cuenta_contable_id == cuenta_iva.id
        assert iva[0].debito_credito == D

    def test_nc_fv_usa_cuenta_devolucion_de_la_tarifa_iva(self):
        """
        NC venta: la base va a la devolución parametrizada en la fila de tarifa.
        """
        suf = uuid4().hex[:4]
        cuenta_dev_tarifa = cuenta_detalle_contabilidad(cuenta_contable=f"4176{suf}")
        doc, _, cuenta_puente, _, _ = _doc_servicio_nota(
            clase_documento=NC_FV,
            cuenta_devoluciones_tarifa=cuenta_dev_tarifa,
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        assert base[0].cuenta_contable_id == cuenta_dev_tarifa.id
        assert base[0].cuenta_contable_id != cuenta_puente.id

    def test_nd_fv_base_usa_puente_y_repite_naturaleza(self):
        """
        ND venta: base → puente; naturaleza C (repite FV).
        """
        doc, cuenta_proceso, cuenta_puente, cuenta_iva, _ = _doc_servicio_nota(
            clase_documento=ND_FV
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        iva = _lineas_capa(lineas, "iva")
        assert base[0].cuenta_contable_id == cuenta_puente.id
        assert base[0].cuenta_contable_id != cuenta_proceso.id
        assert base[0].debito_credito == C
        assert iva[0].cuenta_contable_id == cuenta_iva.id
        assert iva[0].debito_credito == C

    def test_nd_fv_usa_cuenta_descuentos_si_esta_parametrizada(self):
        """
        ND venta: prioriza cuenta_contable_descuentos sobre devoluciones.
        """
        doc, _, cuenta_devol, _, cuenta_desc = _doc_servicio_nota(
            clase_documento=ND_FV,
            con_cuenta_descuentos=True,
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        assert cuenta_desc is not None
        assert base[0].cuenta_contable_id == cuenta_desc.id
        assert base[0].cuenta_contable_id != cuenta_devol.id

    def test_nc_fv_sin_puente_lanza_ctbevt_030(self):
        doc, _, _, _, _ = _doc_servicio_nota(clase_documento=NC_FV, con_puente=False)
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.validar_reglas(doc)
        assert exc.value.code == "CTBEVT_030"
        assert "Devoluciones" in exc.value.message

    def test_nd_fv_sin_puente_lanza_ctbevt_030(self):
        doc, _, _, _, _ = _doc_servicio_nota(clase_documento=ND_FV, con_puente=False)
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.validar_reglas(doc)
        assert exc.value.code == "CTBEVT_030"
        assert "Descuentos" in exc.value.message

    def test_nc_fc_hereda_cuenta_proceso_fc_e_invierte(self):
        """
        NC compra: no usa puente de venta; hereda proceso FC e invierte (base D→C).
        """
        doc, cuenta_proceso, _, cuenta_iva, _ = _doc_servicio_nota(
            clase_documento=NC_FC
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        iva = _lineas_capa(lineas, "iva")
        assert base[0].cuenta_contable_id == cuenta_proceso.id
        assert base[0].debito_credito == C
        assert iva[0].cuenta_contable_id == cuenta_iva.id
        assert iva[0].debito_credito == C

    def test_nd_fc_hereda_cuenta_proceso_fc_y_repite(self):
        doc, cuenta_proceso, _, cuenta_iva, _ = _doc_servicio_nota(
            clase_documento=ND_FC
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        iva = _lineas_capa(lineas, "iva")
        assert base[0].cuenta_contable_id == cuenta_proceso.id
        assert base[0].debito_credito == D
        assert iva[0].debito_credito == D

    def test_fv_sigue_usando_proceso_no_puente(self):
        doc, cuenta_proceso, cuenta_puente, _, _ = _doc_servicio_nota(
            clase_documento=FV
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        assert base[0].cuenta_contable_id == cuenta_proceso.id
        assert base[0].cuenta_contable_id != cuenta_puente.id
        assert base[0].debito_credito == C


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorTipoInventarioNotasMercancia:
    def test_nc_fv_inventario_invierte_y_costo_invierte(self):
        """NC FV: invent.

        D (invierte C); costo C (invierte D); mismas cuentas FV.
        """
        doc, _, puente, c_inv, c_costo = _doc_mercancia_nota(clase_documento=NC_FV)
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = _lineas_capa(lineas, "base")
        inv = _lineas_capa(lineas, "inventario")
        costo = _lineas_capa(lineas, "costo")
        assert base[0].cuenta_contable_id == puente.id
        assert len(inv) == 1
        assert inv[0].cuenta_contable_id == c_inv.id
        assert inv[0].debito_credito == D
        assert inv[0].valor_movimiento == Decimal("800.00")
        assert len(costo) == 1
        assert costo[0].cuenta_contable_id == c_costo.id
        assert costo[0].debito_credito == C

    def test_nd_fv_inventario_repite_y_costo_repite(self):
        doc, _, puente, c_inv, c_costo = _doc_mercancia_nota(clase_documento=ND_FV)
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        inv = _lineas_capa(lineas, "inventario")
        costo = _lineas_capa(lineas, "costo")
        assert _lineas_capa(lineas, "base")[0].cuenta_contable_id == puente.id
        assert inv[0].cuenta_contable_id == c_inv.id
        assert inv[0].debito_credito == C
        assert costo[0].cuenta_contable_id == c_costo.id
        assert costo[0].debito_credito == D

    def test_nc_fc_mercancia_omite_inventario_y_cuadra(self):
        """
        Regresión NCP: en familia compra el costo va en proceso; no asentar inventario
        aparte (descuadraba si proceso e inventario son la misma cuenta).
        """
        Periodo.objects.get_or_create(
            anio=2026,
            mes=6,
            defaults={"estado": EstadoPeriodoChoices.ABIERTO},
        )
        suf = uuid4().hex[:4]
        bodega = BodegaFactory(activo=True, prefijo=f"C{suf}"[:5])
        tipo_doc = TipoDocumentoFactory(
            clase_documento=NC_FC,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_inv = TipoDeInventarioFactory(
            activo=True,
            es_servicio=False,
            controla_inventario=True,
            tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
            descripcion=f"Merc NCP {uuid4().hex[:6]}",
        )
        tarifa_iva = DianTarifaIvaFactory(
            porcentaje=Decimal("19"),
            exento=False,
            excluido=False,
            activo=True,
        )
        producto = ProductoFactory(
            activo=True,
            tipo_inventario=tipo_inv,
            tarifa_iva=tarifa_iva,
            codigo=f"NC{uuid4().hex[:8]}",
        )
        # Misma cuenta proceso e inventario (caso real empresa 317 / BIENES).
        cuenta_bienes = cuenta_detalle_contabilidad(cuenta_contable=f"1435{suf}")
        registro, _ = parametrizar_tipo_inventario_contabilidad(
            tipo_inventario=tipo_inv,
            clase_documento=FC,
            tarifa_iva=tarifa_iva,
            cuenta_proceso=cuenta_bienes,
        )
        tarifa_row = registro.tarifas_iva.first()
        tarifa_row.cuenta_contable_inventario = cuenta_bienes
        tarifa_row.save(update_fields=["cuenta_contable_inventario"])

        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=FC,
            cuenta_contable=cuenta_detalle_contabilidad(
                cuenta_contable=f"2205{uuid4().hex[:4]}"
            ),
        )
        user = UserFactory(is_superuser=True)
        tercero = TerceroFactory(activo=True)
        base = Decimal("600000")
        iva = Decimal("114000")
        total = base + iva
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            forma_de_pago=forma,
            prefijo=bodega.prefijo,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            tot_gran_total=total,
            usuario=user,
            anulado=False,
        )
        DocumentoItemFactory(
            documento=doc,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=tercero,
            cantidad=Decimal("60"),
            costo_unitario=10000.0,
            precio_unitario=float(base),
            tot_base=base,
            tot_valor_iva=iva,
            impuesto_iva=tarifa_iva,
            tot_gran_total=total,
            ibua_valor=Decimal("0"),
            icui_valor=Decimal("0"),
            licor_valor=Decimal("0"),
            cigarrillo_valor=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert _lineas_capa(lineas, "inventario") == []
        assert _lineas_capa(lineas, "costo") == []
        base_l = _lineas_capa(lineas, "base")
        iva_l = _lineas_capa(lineas, "iva")
        assert len(base_l) == 1
        assert base_l[0].cuenta_contable_id == cuenta_bienes.id
        assert base_l[0].debito_credito == C
        assert base_l[0].valor_movimiento == base
        assert len(iva_l) == 1
        assert iva_l[0].debito_credito == C
        debitos = sum(l.valor_movimiento for l in lineas if l.debito_credito == D)
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == C)
        assert debitos == creditos == total


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorTipoInventarioMercanciaFv:
    """
    FV mercancía: debe asentar inventario (CR) y costo de ventas (DB).
    """

    def test_fv_con_costo_asienta_inventario_y_costo(self):
        doc, _, _, c_inv, c_costo = _doc_mercancia_nota(
            clase_documento=FV,
            costo_unitario=Decimal("400"),
            cantidad=Decimal("2"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        inv = _lineas_capa(lineas, "inventario")
        costo = _lineas_capa(lineas, "costo")
        assert len(inv) == 1
        assert inv[0].cuenta_contable_id == c_inv.id
        assert inv[0].debito_credito == C
        assert inv[0].valor_movimiento == Decimal("800.00")
        assert len(costo) == 1
        assert costo[0].cuenta_contable_id == c_costo.id
        assert costo[0].debito_credito == D
        assert costo[0].valor_movimiento == Decimal("800.00")

    def test_fv_sin_costo_en_item_usa_costo_ultimo_producto(self):
        doc, _, _, c_inv, c_costo = _doc_mercancia_nota(
            clase_documento=FV,
            costo_unitario=Decimal("0"),
            cantidad=Decimal("2"),
        )
        item = doc.documentos_items.first()
        producto = item.producto
        producto.costo_ultimo = Decimal("250")
        producto.save(update_fields=["costo_ultimo"])
        item.costo_unitario = 0
        item.save(update_fields=["costo_unitario"])

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        inv = _lineas_capa(lineas, "inventario")
        costo = _lineas_capa(lineas, "costo")
        assert len(inv) == 1
        assert inv[0].cuenta_contable_id == c_inv.id
        assert inv[0].valor_movimiento == Decimal("500.00")
        assert len(costo) == 1
        assert costo[0].cuenta_contable_id == c_costo.id
        assert costo[0].valor_movimiento == Decimal("500.00")

    def test_fv_sin_costo_disponible_lanza_ctbevt_033(self):
        doc, _, _, _, _ = _doc_mercancia_nota(
            clase_documento=FV,
            costo_unitario=Decimal("0"),
            cantidad=Decimal("2"),
        )
        item = doc.documentos_items.first()
        producto = item.producto
        producto.costo_ultimo = Decimal("0")
        producto.save(update_fields=["costo_ultimo"])
        item.costo_unitario = 0
        item.save(update_fields=["costo_unitario"])

        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.validar_reglas(doc)
        assert exc.value.code == "CTBEVT_033"
        assert "costo unitario" in exc.value.message.lower()
