"""Pruebas motor tipo inventario v1 — validación y capa base."""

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
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_conceptos_venta_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    producto_servicio_sin_inventario,
)
from ewoa.contabilidad.tests.factories import FormaPagoCuentaContableFactory
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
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


def _documento_servicio():
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(
        activo=True,
        prefijo=f"T{suf}"[:5],
        descripcion=f"Bodega TI {suf}",
    )
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_inv = TipoDeInventarioFactory(
        activo=True,
        es_servicio=True,
        controla_inventario=False,
        descripcion=f"Servicio TI {uuid4().hex[:8]}",
    )
    producto, tarifa_iva = producto_servicio_sin_inventario(
        tipo_inventario=tipo_inv,
        codigo=f"SRV{uuid4().hex[:8]}",
    )
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=producto.tipo_inventario,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        tarifa_iva=tarifa_iva,
    )
    parametrizar_conceptos_venta_contabilidad()
    forma = FormaDePagoFactory(activo=True)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_detalle_contabilidad(
            cuenta_contable=f"1305{uuid4().hex[:4]}"
        ),
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=Decimal("1000"),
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
        precio_unitario=1000.0,
        tot_base=Decimal("1000"),
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa_iva,
        tot_gran_total=Decimal("1000"),
    )
    return doc, tarifa_iva


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestTipoInventarioReglasV1:
    def test_validar_reglas_sin_generar_lineas(self):
        doc, _ = _documento_servicio()
        MotorReglasInventarioV1.validar_reglas(doc)

    def test_sin_tarifa_iva_en_item_usa_parametrizacion_por_defecto(self):
        doc, _ = _documento_servicio()
        item = doc.documentos_items.first()
        item.impuesto_iva = None
        item.save(update_fields=["impuesto_iva"])

        MotorReglasInventarioV1.validar_reglas(doc)
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        assert len(base) == 1
        assert base[0].valor_movimiento == Decimal("1000")

    def test_sin_parametrizacion_tarifa_falla_ctbevt_030(self):
        doc, tarifa = _documento_servicio()
        from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
            TipoInventarioTarifaIvaCuentaContable,
        )

        TipoInventarioTarifaIvaCuentaContable.objects.filter(tarifa_iva=tarifa).delete()

        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.validar_reglas(doc)
        assert exc.value.code == "CTBEVT_030"
        assert "Tipo de inventario / PUC" in exc.value.message

    def test_producto_sin_tipo_inventario_mensaje_descriptivo(self):
        doc, _ = _documento_servicio()
        producto = doc.documentos_items.first().producto
        producto.tipo_inventario = None
        producto.save(update_fields=["tipo_inventario"])

        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.validar_reglas(doc)
        assert exc.value.code == "CTBEVT_008"
        assert producto.descripcion in exc.value.message
        assert producto.codigo in exc.value.message
        assert "Inventario → Productos" in exc.value.message

    def test_genera_linea_base_opuesta_a_forma_pago(self):
        doc, _ = _documento_servicio()
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        assert len(base) == 1
        assert base[0].debito_credito == "C"
        assert base[0].valor_movimiento == Decimal("1000")

    def test_valor_bolsas_genera_linea_concepto_sin_inflar_base(self):
        doc, _ = _documento_servicio()
        doc.valor_total_bolsas = Decimal("300")
        doc.tot_gran_total = Decimal("1300")
        doc.save(update_fields=["valor_total_bolsas", "tot_gran_total"])

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        bolsa = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "conceptos_venta"
            and (l.regla_motor or {}).get("concepto") == "bolsa"
        ]
        assert len(base) == 1
        assert base[0].valor_movimiento == Decimal("1000")
        assert bolsa[0].valor_movimiento == Decimal("300")

        debitos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "D")
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "C")
        assert debitos == creditos

    def test_valor_flete_genera_linea_concepto_sin_inflar_base(self):
        doc, _ = _documento_servicio()
        doc.valor_flete = Decimal("1010")
        doc.tot_gran_total = Decimal("2010")
        doc.save(update_fields=["valor_flete", "tot_gran_total"])

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        flete = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "conceptos_venta"
            and (l.regla_motor or {}).get("concepto") == "flete"
        ]
        assert len(base) == 1
        assert base[0].valor_movimiento == Decimal("1000")
        assert flete[0].valor_movimiento == Decimal("1010")

    def test_domicilio_genera_linea_concepto_sin_inflar_base(self):
        doc, _ = _documento_servicio()
        doc.domicilio_activo = True
        doc.domicilio_monto = Decimal("2500")
        doc.tot_gran_total = Decimal("3500")
        doc.save(
            update_fields=["domicilio_activo", "domicilio_monto", "tot_gran_total"]
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        domicilio = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "conceptos_venta"
            and (l.regla_motor or {}).get("concepto") == "domicilio"
        ]
        assert len(base) == 1
        assert base[0].valor_movimiento == Decimal("1000")
        assert domicilio[0].valor_movimiento == Decimal("2500")

    def test_cargos_cabecera_combinados_cuadran_asiento(self):
        doc, _ = _documento_servicio()
        doc.valor_total_bolsas = Decimal("300")
        doc.valor_flete = Decimal("500")
        doc.domicilio_activo = True
        doc.domicilio_monto = Decimal("210")
        doc.tot_gran_total = Decimal("2010")
        doc.save(
            update_fields=[
                "valor_total_bolsas",
                "valor_flete",
                "domicilio_activo",
                "domicilio_monto",
                "tot_gran_total",
            ]
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        assert len(base) == 1
        assert base[0].valor_movimiento == Decimal("1000")

        debitos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "D")
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "C")
        assert debitos == creditos

    def test_domicilio_inactivo_no_se_suma_a_cargos_cabecera(self):
        doc, _ = _documento_servicio()
        doc.domicilio_activo = False
        doc.domicilio_monto = Decimal("2500")
        doc.tot_gran_total = Decimal("1000")
        doc.save(
            update_fields=["domicilio_activo", "domicilio_monto", "tot_gran_total"]
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        assert len(base) == 1
        assert base[0].valor_movimiento == Decimal("1000")
