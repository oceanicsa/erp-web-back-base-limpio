"""Pruebas motor conceptos de venta — propina, bolsa, domicilio, flete."""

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
from ewoa.inventory.models.documentos import DocumentoPago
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


def _documento_base(**doc_kwargs):
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(
        activo=True,
        prefijo=f"C{suf}"[:5],
        descripcion=f"Bodega CV {suf}",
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
        descripcion=f"Servicio CV {uuid4().hex[:8]}",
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
            cuenta_contable=f"1105{uuid4().hex[:4]}"
        ),
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)

    tot_gran_total = Decimal(str(doc_kwargs.pop("tot_gran_total", Decimal("1000"))))
    valor_bolsas = Decimal(str(doc_kwargs.pop("valor_total_bolsas", Decimal("0"))))
    valor_flete = Decimal(str(doc_kwargs.pop("valor_flete", Decimal("0"))))
    domicilio_activo = bool(doc_kwargs.pop("domicilio_activo", False))
    domicilio_monto = Decimal(str(doc_kwargs.pop("domicilio_monto", Decimal("0"))))
    cargos_cabecera = (
        valor_bolsas
        + valor_flete
        + (domicilio_monto if domicilio_activo else Decimal("0"))
    )
    item_total = tot_gran_total - cargos_cabecera

    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        usuario=user,
        anulado=False,
        tot_gran_total=tot_gran_total,
        valor_total_bolsas=valor_bolsas,
        valor_flete=valor_flete,
        domicilio_activo=domicilio_activo,
        domicilio_monto=domicilio_monto,
        **doc_kwargs,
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
        precio_unitario=float(item_total),
        tot_base=item_total,
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa_iva,
        tot_gran_total=item_total,
    )
    return doc


def _lineas_concepto(lineas, concepto: str):
    return [
        l
        for l in lineas
        if (l.regla_motor or {}).get("capa") == "conceptos_venta"
        and (l.regla_motor or {}).get("concepto") == concepto
    ]


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorConceptosVentaReglasV1:
    def test_bolsa_genera_linea_en_cuenta_parametrizada(self):
        doc = _documento_base(
            tot_gran_total=Decimal("1300"),
            valor_total_bolsas=Decimal("300"),
        )
        from ewoa.contabilidad.models.config_conceptos_venta import (
            ConfigConceptosVentaEmpresa,
        )

        config = ConfigConceptosVentaEmpresa.objects.get()

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        bolsa = _lineas_concepto(lineas, "bolsa")
        assert len(bolsa) == 1
        assert bolsa[0].valor_movimiento == Decimal("300")
        assert bolsa[0].cuenta_contable_id == config.cuenta_bolsa_id
        assert bolsa[0].debito_credito == "C"

        base = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "tipo_inventario"
            and (l.regla_motor or {}).get("subcapa") == "base"
        ]
        assert base[0].valor_movimiento == Decimal("1000")

    def test_propina_genera_linea_y_fp_incluye_propina(self):
        doc = _documento_base(tot_gran_total=Decimal("1000"))
        from ewoa.contabilidad.models.config_conceptos_venta import (
            ConfigConceptosVentaEmpresa,
        )

        config = ConfigConceptosVentaEmpresa.objects.get()
        DocumentoPago.objects.create(
            documento=doc,
            forma_pago=doc.forma_de_pago,
            valor_pago=Decimal("1000"),
            valor_propina=Decimal("5000"),
            usuario=doc.usuario,
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        propina = _lineas_concepto(lineas, "propina")
        assert len(propina) == 1
        assert propina[0].valor_movimiento == Decimal("5000")
        assert propina[0].cuenta_contable_id == config.cuenta_propina_id

        fp = [l for l in lineas if (l.regla_motor or {}).get("capa") == "forma_pago"]
        assert fp[0].valor_movimiento == Decimal("6000")

    def test_sin_cuenta_parametrizada_falla_ctbevt_080(self):
        from ewoa.contabilidad.models.config_conceptos_venta import (
            ConfigConceptosVentaEmpresa,
        )

        doc = _documento_base(
            tot_gran_total=Decimal("1300"),
            valor_total_bolsas=Decimal("300"),
        )
        ConfigConceptosVentaEmpresa.objects.all().delete()

        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.validar_reglas(doc)
        assert exc.value.code == "CTBEVT_080"
        assert "Bolsa" in exc.value.message

    def test_cargos_combinados_cuadran_asiento(self):
        doc = _documento_base(
            tot_gran_total=Decimal("2010"),
            valor_total_bolsas=Decimal("300"),
            valor_flete=Decimal("500"),
            domicilio_activo=True,
            domicilio_monto=Decimal("210"),
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert _lineas_concepto(lineas, "bolsa")[0].valor_movimiento == Decimal("300")
        assert _lineas_concepto(lineas, "flete")[0].valor_movimiento == Decimal("500")
        assert _lineas_concepto(lineas, "domicilio")[0].valor_movimiento == Decimal(
            "210"
        )

        debitos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "D")
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "C")
        assert debitos == creditos
