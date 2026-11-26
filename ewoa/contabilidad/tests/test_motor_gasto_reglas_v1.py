"""
Pruebas motor de reglas contables — Factura de Compra modo Gastos (HU-04).
"""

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
from ewoa.contabilidad.models.gasto_cuenta_contable import (
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
    GastoImpuestoIbuaCuentaContable,
    GastoImpuestoIcuiCuentaContable,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    GastoRetencionCuentaContableFactory,
)
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoPagoChoices,
    ModoDetalleDocumentoChoices,
)
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _cuenta(**kwargs):
    return cuenta_detalle_contabilidad(**kwargs)


def _gasto(**kwargs):
    token = uuid4().hex[:8]
    defaults = {
        "codigo": f"MG{token}",
        "nombre": f"Motor gasto {token}",
        "activo": True,
    }
    defaults.update(kwargs)
    return Gasto.objects.create(**defaults)


def _doc_gasto(  # pylint: disable=too-many-arguments,too-many-locals
    *,
    total: Decimal,
    lineas: list[dict],
    clase_documento: int = TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    con_fp: bool = True,
    cuenta_fp=None,
    clase_fp: int | None = None,
):
    """Crea documento modo GASTO (familia compra) con líneas de GastoDocumento.

    Cada dict de ``lineas``:   gasto, valor_base, porcentaje_iva=0,
    porcentaje_consumo=0,   valor_icui=0, valor_ibua=0

    ``clase_fp``: clase de la fila FormaPagoCuentaContable (default FC). Útil para
    probar fallback legacy DS.
    """
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    BodegaFactory(activo=True, prefijo="FC")
    tipo_doc = TipoDocumentoFactory(
        clase_documento=clase_documento,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        prefijo="FC",
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=total,
        usuario=user,
        anulado=False,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
    )

    for raw in lineas:
        valor_base = Decimal(str(raw["valor_base"]))
        pct_iva = Decimal(str(raw.get("porcentaje_iva", 0)))
        pct_cons = Decimal(str(raw.get("porcentaje_consumo", 0)))
        valor_iva = (valor_base * pct_iva / Decimal("100")).quantize(
            Decimal("0.000001")
        )
        valor_consumo = (valor_base * pct_cons / Decimal("100")).quantize(
            Decimal("0.000001")
        )
        valor_icui = Decimal(str(raw.get("valor_icui", 0)))
        valor_ibua = Decimal(str(raw.get("valor_ibua", 0)))
        valor_total = valor_base + valor_iva + valor_consumo + valor_icui + valor_ibua
        GastoDocumento.objects.create(
            documento=doc,
            gasto=raw["gasto"],
            valor_base=valor_base,
            porcentaje_iva=pct_iva,
            valor_iva=valor_iva,
            porcentaje_consumo=pct_cons,
            valor_consumo=valor_consumo,
            valor_icui=valor_icui,
            valor_ibua=valor_ibua,
            valor_total=valor_total,
            observacion=raw.get("observacion"),
        )

    if con_fp:
        forma = FormaDePagoFactory(activo=True)
        cuenta = cuenta_fp or _cuenta(cuenta_contable=f"2205{uuid4().hex[:4]}")
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=(
                clase_fp
                if clase_fp is not None
                else TipoDocumentoConstants.CLASE_FACTURA_COMPRA
            ),
            cuenta_contable=cuenta,
        )
        doc.forma_de_pago = forma
        doc.save(update_fields=["forma_de_pago"])

    return doc, getattr(doc, "forma_de_pago", None)


def _fc_gasto(
    *, total: Decimal, lineas: list[dict], con_fp: bool = True, cuenta_fp=None
):
    return _doc_gasto(
        total=total,
        lineas=lineas,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        con_fp=con_fp,
        cuenta_fp=cuenta_fp,
    )


def _parametrizar_gasto(gasto, *, con_iva: bool = True, cuenta_contrapartida=None):
    cuenta_g = _cuenta(cuenta_contable=f"5135{uuid4().hex[:4]}")
    cuenta_iva = _cuenta(cuenta_contable=f"2408{uuid4().hex[:4]}") if con_iva else None
    cuenta_ctp = cuenta_contrapartida or _cuenta(
        cuenta_contable=f"2205{uuid4().hex[:4]}"
    )
    return GastoCuentaContable.objects.create(
        gasto=gasto,
        cuenta_contable_gasto=cuenta_g,
        cuenta_contable_iva=cuenta_iva,
        cuenta_contable_contrapartida=cuenta_ctp,
    )


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorGastosReglasV1:
    def test_asiento_base_iva_inc_y_credito_contrapartida_gasto(self):
        gasto = _gasto()
        regla = _parametrizar_gasto(gasto, con_iva=True)
        cuenta_inc = _cuenta(cuenta_contable=f"1355{uuid4().hex[:4]}")
        GastoImpuestoConsumoCuentaContable.objects.create(cuenta_contable=cuenta_inc)

        # base 100000 + IVA 19% + consumo 8% = 127000
        doc, _ = _fc_gasto(
            total=Decimal("127000"),
            con_fp=False,
            lineas=[
                {
                    "gasto": gasto,
                    "valor_base": Decimal("100000"),
                    "porcentaje_iva": Decimal("19"),
                    "porcentaje_consumo": Decimal("8"),
                }
            ],
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        debitos = [
            linea
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.DEBITO
        ]
        creditos = [
            linea
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.CREDITO
        ]

        assert len(debitos) == 3
        assert len(creditos) == 1
        assert sum(linea.valor_movimiento for linea in debitos) == Decimal("127000")
        assert creditos[0].valor_movimiento == Decimal("127000")
        assert creditos[0].cuenta_contable_id == regla.cuenta_contable_contrapartida_id

        por_cuenta = {
            linea.cuenta_contable_id: linea.valor_movimiento for linea in debitos
        }
        assert por_cuenta[regla.cuenta_contable_gasto_id] == Decimal("100000")
        assert por_cuenta[regla.cuenta_contable_iva_id] == Decimal("19000")
        assert por_cuenta[cuenta_inc.id] == Decimal("8000")

    def test_solo_base_sin_impuestos(self):
        gasto = _gasto()
        regla = _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _fc_gasto(
            total=Decimal("50000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("50000")}],
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert len(lineas) == 2  # debito gasto + credito FP
        debito = next(
            linea
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.DEBITO
        )
        assert debito.cuenta_contable_id == regla.cuenta_contable_gasto_id
        assert debito.valor_movimiento == Decimal("50000")

    def test_multiples_lineas_agrega_debitos(self):
        g1 = _gasto()
        g2 = _gasto()
        r1 = _parametrizar_gasto(g1, con_iva=True)
        r2 = _parametrizar_gasto(g2, con_iva=True)
        doc, _ = _fc_gasto(
            total=Decimal("238000"),
            lineas=[
                {
                    "gasto": g1,
                    "valor_base": Decimal("100000"),
                    "porcentaje_iva": Decimal("19"),
                },
                {
                    "gasto": g2,
                    "valor_base": Decimal("100000"),
                    "porcentaje_iva": Decimal("19"),
                },
            ],
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        debitos = [
            linea
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.DEBITO
        ]
        # 2 bases + 2 IVA
        assert len(debitos) == 4
        ids_gasto = {r1.cuenta_contable_gasto_id, r2.cuenta_contable_gasto_id}
        assert {
            linea.cuenta_contable_id
            for linea in debitos
            if linea.cuenta_contable_id in ids_gasto
        } == ids_gasto

    def test_sin_regla_gasto_queda_pendiente_ctbevt_070(self):
        gasto = _gasto()
        doc, _ = _fc_gasto(
            total=Decimal("10000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("10000")}],
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_070"
        assert "cuenta contable configurada" in exc.value.message.lower()

    def test_iva_sin_cuenta_iva_ctbevt_071(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _fc_gasto(
            total=Decimal("119000"),
            lineas=[
                {
                    "gasto": gasto,
                    "valor_base": Decimal("100000"),
                    "porcentaje_iva": Decimal("19"),
                }
            ],
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_071"
        assert "sin cuenta" in exc.value.message.lower()

    def test_icui_ibua_en_asiento(self):
        gasto = _gasto()
        regla = _parametrizar_gasto(gasto, con_iva=False)
        cuenta_icui = _cuenta(cuenta_contable=f"2408{uuid4().hex[:4]}")
        cuenta_ibua = _cuenta(cuenta_contable=f"2408{uuid4().hex[:4]}")
        GastoImpuestoIcuiCuentaContable.objects.create(cuenta_contable=cuenta_icui)
        GastoImpuestoIbuaCuentaContable.objects.create(cuenta_contable=cuenta_ibua)

        doc, _ = _fc_gasto(
            total=Decimal("115000"),
            lineas=[
                {
                    "gasto": gasto,
                    "valor_base": Decimal("100000"),
                    "valor_icui": Decimal("10000"),
                    "valor_ibua": Decimal("5000"),
                }
            ],
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        debitos = [
            linea
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.DEBITO
        ]
        por_cuenta = {
            linea.cuenta_contable_id: linea.valor_movimiento for linea in debitos
        }
        assert por_cuenta[regla.cuenta_contable_gasto_id] == Decimal("100000")
        assert por_cuenta[cuenta_icui.id] == Decimal("10000")
        assert por_cuenta[cuenta_ibua.id] == Decimal("5000")

    def test_icui_sin_cuenta_global_ctbevt_077(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        GastoImpuestoIcuiCuentaContable.objects.all().delete()
        doc, _ = _fc_gasto(
            total=Decimal("110000"),
            lineas=[
                {
                    "gasto": gasto,
                    "valor_base": Decimal("100000"),
                    "valor_icui": Decimal("10000"),
                }
            ],
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_077"

    def test_ibua_sin_cuenta_global_ctbevt_078(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        GastoImpuestoIbuaCuentaContable.objects.all().delete()
        doc, _ = _fc_gasto(
            total=Decimal("105000"),
            lineas=[
                {
                    "gasto": gasto,
                    "valor_base": Decimal("100000"),
                    "valor_ibua": Decimal("5000"),
                }
            ],
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_078"

    def test_consumo_sin_cuenta_global_ctbevt_072(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        GastoImpuestoConsumoCuentaContable.objects.all().delete()
        doc, _ = _fc_gasto(
            total=Decimal("108000"),
            lineas=[
                {
                    "gasto": gasto,
                    "valor_base": Decimal("100000"),
                    "porcentaje_consumo": Decimal("8"),
                }
            ],
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_072"
        assert "pendiente por configurar" in exc.value.message.lower()

    def test_sin_lineas_gasto_ctbevt_073(self):
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cuenta_contable=_cuenta(),
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 15),
            tercero=TerceroFactory(activo=True),
            tot_gran_total=Decimal("1000"),
            usuario=UserFactory(is_superuser=True),
            anulado=False,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            modo_detalle=ModoDetalleDocumentoChoices.GASTO,
            forma_de_pago=forma,
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_073"

    def test_total_no_cuadra_con_lineas_ctbevt_076(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _fc_gasto(
            total=Decimal("99999"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("10000")}],
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_076"

    def test_sin_contrapartida_ctbevt_079(self):
        gasto = _gasto()
        cuenta_g = _cuenta(cuenta_contable=f"5135{uuid4().hex[:4]}")
        GastoCuentaContable.objects.create(
            gasto=gasto,
            cuenta_contable_gasto=cuenta_g,
            cuenta_contable_iva=None,
        )
        doc, _ = _fc_gasto(
            total=Decimal("10000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("10000")}],
            con_fp=False,
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_079"

    def test_modo_gasto_en_fv_rechazado_ctbevt_075(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=_cuenta(),
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            fecha=date(2026, 6, 15),
            tercero=TerceroFactory(activo=True),
            tot_gran_total=Decimal("10000"),
            usuario=UserFactory(is_superuser=True),
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
            modo_detalle=ModoDetalleDocumentoChoices.GASTO,
            forma_de_pago=forma,
        )
        GastoDocumento.objects.create(
            documento=doc,
            gasto=gasto,
            valor_base=Decimal("10000"),
            valor_total=Decimal("10000"),
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_075"

    def test_ds_modo_gasto_hereda_fc(self):
        gasto = _gasto()
        regla = _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _doc_gasto(
            total=Decimal("25000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("25000")}],
            clase_documento=TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        debitos = [
            linea
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.DEBITO
        ]
        assert len(debitos) == 1
        assert debitos[0].cuenta_contable_id == regla.cuenta_contable_gasto_id
        assert debitos[0].valor_movimiento == Decimal("25000")

    def test_nc_compra_modo_gasto_invierte_naturaleza(self):
        gasto = _gasto()
        regla = _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _doc_gasto(
            total=Decimal("15000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("15000")}],
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        # NC compra: contrapartida Débito; gasto base (opuesto) es Crédito.
        gastos_base = [
            linea
            for linea in lineas
            if (linea.regla_motor or {}).get("subcapa") == "base"
        ]
        assert len(gastos_base) == 1
        assert gastos_base[0].debito_credito == DebitoCreditoChoices.CREDITO
        assert gastos_base[0].cuenta_contable_id == regla.cuenta_contable_gasto_id

    def test_ds_fallback_fp_legacy_clase_ds(self):
        """
        Si solo hay fila FP con clase DS (legacy), el motor la encuentra.
        """
        gasto = _gasto()
        regla = _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _doc_gasto(
            total=Decimal("10000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("10000")}],
            clase_documento=TipoDocumentoConstants.CLASE_DOC_SOPORTE,
            clase_fp=TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert len(lineas) == 2
        assert any(
            linea.cuenta_contable_id == regla.cuenta_contable_gasto_id
            for linea in lineas
        )

    def test_validar_reglas_ok_sin_generar(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _fc_gasto(
            total=Decimal("25000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("25000")}],
        )
        MotorReglasInventarioV1.validar_reglas(doc)

    def test_producto_sigue_sin_usar_capa_gasto(self):
        """
        Documento PRODUCTO no debe entrar a rama gastos aunque existan reglas.
        """
        from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
            parametrizar_tipo_inventario_contabilidad,
            producto_servicio_sin_inventario,
        )
        from ewoa.inventory.tests.factories import DocumentoItemFactory

        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True, prefijo="FV")
        tipo_doc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        producto, tarifa = producto_servicio_sin_inventario()
        parametrizar_tipo_inventario_contabilidad(
            tipo_inventario=producto.tipo_inventario,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            tarifa_iva=tarifa,
        )
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=_cuenta(),
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            fecha=date(2026, 6, 15),
            tercero=TerceroFactory(activo=True),
            tot_gran_total=Decimal("1000"),
            usuario=UserFactory(is_superuser=True),
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
            modo_detalle=ModoDetalleDocumentoChoices.PRODUCTO,
            forma_de_pago=forma,
        )
        DocumentoItemFactory(
            documento=doc,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            cantidad=1,
            precio_unitario=1000,
            tot_base=Decimal("1000"),
            tot_valor_iva=Decimal("0"),
            impuesto_iva=tarifa,
            tot_gran_total=Decimal("1000"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert lineas
        assert any(
            (linea.regla_motor or {}).get("capa") == "forma_pago" for linea in lineas
        )
        assert not any(
            (linea.regla_motor or {}).get("capa") == "gasto" for linea in lineas
        )

    def test_asiento_cuadra_con_centavos(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=True)
        # 19% de 100.50 = 19.095 → usamos valores ya calculados en línea
        doc, _ = _fc_gasto(
            total=Decimal("119.50"),
            lineas=[
                {
                    "gasto": gasto,
                    "valor_base": Decimal("100.50"),
                    "porcentaje_iva": Decimal("19"),
                }
            ],
        )
        # Ajustar totales de la línea al valor real del documento helper
        linea = GastoDocumento.objects.get(documento=doc)
        # recalcular: 100.50 * 0.19 = 19.095
        assert linea.valor_iva == Decimal("19.095000")
        assert linea.valor_total == Decimal("119.595000")
        # forzar cabecera alineada
        doc.tot_gran_total = linea.valor_total
        doc.save(update_fields=["tot_gran_total"])

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        debitos = sum(
            linea.valor_movimiento
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            linea.valor_movimiento
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert abs(debitos - creditos) <= Decimal("0.01")

    def test_regla_motor_incluye_metadatos_gasto(self):
        gasto = _gasto()
        _parametrizar_gasto(gasto, con_iva=False)
        doc, _ = _fc_gasto(
            total=Decimal("1000"),
            lineas=[{"gasto": gasto, "valor_base": Decimal("1000")}],
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        debito = next(
            linea
            for linea in lineas
            if linea.debito_credito == DebitoCreditoChoices.DEBITO
        )
        meta = debito.regla_motor or {}
        assert meta.get("capa") == "gasto"
        assert meta.get("gasto_id") == gasto.id
        assert meta.get("gasto_doc_id") is not None


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorGastosRetencionMixta:
    def test_fc_gasto_con_y_sin_param_rf_asienta_solo_parametrizado(self):
        g_con = _gasto(nombre="Honorarios abogado")
        g_sin = _gasto(nombre="Papelería oficina")
        _parametrizar_gasto(g_con, con_iva=False)
        _parametrizar_gasto(g_sin, con_iva=False)
        cuenta_rf = _cuenta(cuenta_contable=f"2365{uuid4().hex[:4]}")
        GastoRetencionCuentaContableFactory(
            gasto=g_con,
            cuenta_retefuente_declarante=cuenta_rf,
            cuenta_retefuente_no_declarante=cuenta_rf,
        )
        rf = Decimal("40.00")
        doc, _ = _fc_gasto(
            total=Decimal("2000"),
            lineas=[
                {"gasto": g_con, "valor_base": Decimal("1000")},
                {"gasto": g_sin, "valor_base": Decimal("1000")},
            ],
        )
        doc.tot_valor_retefuente = rf
        doc.tipo_operacion = ConceptoCompraChoices.SERVICIOS
        doc.estado_pago = EstadoPagoChoices.PAGADO
        doc.tercero.es_declarante = True
        doc.tercero.save(update_fields=["es_declarante"])
        doc.save(
            update_fields=["tot_valor_retefuente", "tipo_operacion", "estado_pago"]
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        rf_lineas = [
            linea
            for linea in lineas
            if (linea.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (linea.observaciones or "")
        ]
        assert len(rf_lineas) == 1
        assert rf_lineas[0].cuenta_contable_id == cuenta_rf.id
        assert rf_lineas[0].valor_movimiento == rf
        assert (rf_lineas[0].regla_motor or {}).get("gasto_id") == g_con.id
