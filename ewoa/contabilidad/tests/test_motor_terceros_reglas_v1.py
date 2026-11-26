"""Pruebas motor de reglas terceros / retenciones v1."""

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
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    clase_documento_cuenta_retencion,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.terceros_reglas_v1 import (
    generar_lineas_terceros_retenciones,
    retenciones_aplicables,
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
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _codigo_cuenta(prefijo: str) -> str:
    """Código único: hex corto (p. ej. ``1355`` + 2 chars) choca en UniqueViolation."""
    return f"{prefijo}{uuid4().hex[:10]}"


def _cuenta_detalle(**kwargs):
    return cuenta_detalle_contabilidad(**kwargs)


def _documento_con_retenciones(
    *,
    clase_documento: int,
    es_declarante: bool,
    concepto_compra: int,
    tot_retefuente: Decimal = Decimal("0"),
    tot_reteica: Decimal = Decimal("0"),
    tipo_operacion: int | None = None,
    total: Decimal = Decimal("1000"),
):
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, prefijo="RT")
    clase_param = clase_documento_cuenta_retencion(clase_documento)
    tipo_doc = TipoDocumentoFactory(
        clase_documento=clase_documento,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_inv = TipoDeInventarioFactory(
        activo=True,
        es_servicio=True,
        controla_inventario=False,
        concepto_compra=concepto_compra,
    )
    tarifa_iva = tarifa_iva_sin_impuesto()
    cuenta_proceso = _cuenta_detalle(cuenta_contable=_codigo_cuenta("61"))
    cuenta_rf = _cuenta_detalle(cuenta_contable=_codigo_cuenta("1355"))
    cuenta_ri = _cuenta_detalle(cuenta_contable=_codigo_cuenta("1355"))
    # NC/ND/DS heredan cuentas de FV/FC: se parametriza solo la clase base.
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=clase_param,
        tarifa_iva=tarifa_iva,
        cuenta_proceso=cuenta_proceso,
    )
    producto = ProductoFactory(activo=True, tipo_inventario=tipo_inv)
    TipoInventarioRetencionCuentaContableFactory(
        grupo=producto.grupo,
        clase_documento=clase_param,
        cuenta_retefuente_declarante=cuenta_rf,
        cuenta_retefuente_no_declarante=cuenta_rf,
        cuenta_reteica_declarante=cuenta_ri,
        cuenta_reteica_no_declarante=cuenta_ri,
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True, es_declarante=es_declarante)
    forma = FormaDePagoFactory(activo=True)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=clase_param,
        cuenta_contable=_cuenta_detalle(cuenta_contable=_codigo_cuenta("1305")),
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        forma_de_pago=forma,
        tot_gran_total=total,
        tot_valor_retefuente=tot_retefuente,
        tot_valor_reteica=tot_reteica,
        tipo_operacion=tipo_operacion,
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
    return doc, cuenta_rf, cuenta_ri


def _totales_dc(lineas):
    debitos = sum(
        l.valor_movimiento
        for l in lineas
        if l.debito_credito == DebitoCreditoChoices.DEBITO
    )
    creditos = sum(
        l.valor_movimiento
        for l in lineas
        if l.debito_credito == DebitoCreditoChoices.CREDITO
    )
    return debitos, creditos


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestRetencionesAplicables:
    def test_fv_declarante_aplica_ambas(self):
        rf, ri = retenciones_aplicables(
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            True,
            ConceptoCompraChoices.SERVICIOS,
        )
        assert rf is True and ri is True

    def test_fv_no_declarante_solo_retefuente(self):
        rf, ri = retenciones_aplicables(
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            False,
            ConceptoCompraChoices.COMPRAS,
        )
        assert rf is True and ri is False

    def test_fc_declarante_compras_solo_retefuente(self):
        rf, ri = retenciones_aplicables(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            True,
            ConceptoCompraChoices.COMPRAS,
        )
        assert rf is True and ri is False

    def test_fc_no_declarante_servicios_ambas(self):
        rf, ri = retenciones_aplicables(
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            False,
            ConceptoCompraChoices.SERVICIOS,
        )
        assert rf is True and ri is True

    def test_nc_fv_sigue_aplicabilidad_fv(self):
        rf, ri = retenciones_aplicables(
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            True,
            ConceptoCompraChoices.SERVICIOS,
        )
        assert rf is True and ri is True

    def test_nd_fc_sigue_aplicabilidad_fc(self):
        rf, ri = retenciones_aplicables(
            TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
            True,
            ConceptoCompraChoices.COMPRAS,
        )
        assert rf is True and ri is False


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestTercerosReglasV1:
    def test_fv_declarante_genera_retefuente_y_reteica_debito(self):
        doc, cuenta_rf, cuenta_ri = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("100"),
            tot_reteica=Decimal("50"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        retenciones = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "retencion"
            or "Retención" in (l.observaciones or "")
        ]
        assert len(retenciones) == 2
        rf = next(
            l
            for l in retenciones
            if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (l.observaciones or "")
        )
        ri = next(
            l
            for l in retenciones
            if (l.regla_motor or {}).get("tipo_ret") == "reteica"
            or "reteica" in (l.observaciones or "")
        )
        assert rf.debito_credito == DebitoCreditoChoices.DEBITO
        assert rf.cuenta_contable_id == cuenta_rf.id
        assert rf.valor_movimiento == Decimal("100")
        assert ri.valor_movimiento == Decimal("50")
        debitos, creditos = _totales_dc(lineas)
        assert debitos == creditos == Decimal("1000")

    def test_fv_no_declarante_rechaza_reteica(self):
        doc, _, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_declarante=False,
            concepto_compra=ConceptoCompraChoices.HONORARIOS,
            tot_retefuente=Decimal("80"),
            tot_reteica=Decimal("20"),
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_017"

    def test_fc_declarante_compras_solo_retefuente_credito(self):
        doc, cuenta_rf, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.COMPRAS,
            tot_retefuente=Decimal("120"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        retenciones = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "retencion"
            or "Retención" in (l.observaciones or "")
        ]
        assert len(retenciones) == 1
        assert retenciones[0].debito_credito == DebitoCreditoChoices.CREDITO
        assert retenciones[0].cuenta_contable_id == cuenta_rf.id
        debitos, creditos = _totales_dc(lineas)
        assert debitos == creditos == Decimal("1000")

    def test_fc_no_declarante_servicios_ambas_retenciones(self):
        doc, _, cuenta_ri = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            es_declarante=False,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("100"),
            tot_reteica=Decimal("40"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        retenciones = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("capa") == "retencion"
            or "Retención" in (l.observaciones or "")
        ]
        assert len(retenciones) == 2
        assert any(l.cuenta_contable_id == cuenta_ri.id for l in retenciones)

    def test_rf_prorratea_por_grupo_de_producto(self):
        """RF de cabecera se reparte y asienta por cuenta de cada grupo."""
        from ewoa.inventory.tests.factories import GrupoFactory

        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True, prefijo="MG")
        tipo_doc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_inv = TipoDeInventarioFactory(
            activo=True,
            es_servicio=True,
            controla_inventario=False,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
        )
        tarifa_iva = tarifa_iva_sin_impuesto()
        cuenta_proceso = _cuenta_detalle(cuenta_contable=_codigo_cuenta("61"))
        parametrizar_tipo_inventario_contabilidad(
            tipo_inventario=tipo_inv,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            tarifa_iva=tarifa_iva,
            cuenta_proceso=cuenta_proceso,
        )
        g1 = GrupoFactory(activo=True)
        g2 = GrupoFactory(activo=True)
        c_rf1 = _cuenta_detalle(cuenta_contable=_codigo_cuenta("1355"))
        c_rf2 = _cuenta_detalle(cuenta_contable=_codigo_cuenta("1355"))
        c_ri = _cuenta_detalle(cuenta_contable=_codigo_cuenta("1355"))
        for grupo, cuenta_rf in ((g1, c_rf1), (g2, c_rf2)):
            TipoInventarioRetencionCuentaContableFactory(
                grupo=grupo,
                clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
                cuenta_retefuente_declarante=cuenta_rf,
                cuenta_retefuente_no_declarante=cuenta_rf,
                cuenta_reteica_declarante=c_ri,
                cuenta_reteica_no_declarante=c_ri,
            )
        p1 = ProductoFactory(activo=True, tipo_inventario=tipo_inv, grupo=g1)
        p2 = ProductoFactory(activo=True, tipo_inventario=tipo_inv, grupo=g2)
        user = UserFactory(is_superuser=True)
        tercero = TerceroFactory(activo=True, es_declarante=True)
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cuenta_contable=_cuenta_detalle(cuenta_contable=_codigo_cuenta("1305")),
        )
        total = Decimal("1000")
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            forma_de_pago=forma,
            tot_gran_total=total,
            tot_valor_retefuente=Decimal("100"),
            tot_valor_reteica=Decimal("0"),
            tipo_operacion=ConceptoCompraChoices.SERVICIOS,
            usuario=user,
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        for i, (prod, valor) in enumerate(
            ((p1, Decimal("600")), (p2, Decimal("400"))), start=1
        ):
            DocumentoItemFactory(
                documento=doc,
                numero_item=i,
                bodega=bodega,
                producto=prod,
                centro_costo=CentroDeCostoFactory(activo=True),
                tercero=tercero,
                cantidad=1,
                costo_unitario=0,
                precio_unitario=float(valor),
                tot_base=valor,
                tot_valor_iva=Decimal("0"),
                impuesto_iva=tarifa_iva,
                tot_gran_total=valor,
            )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        rf_lineas = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (l.observaciones or "")
        ]
        assert len(rf_lineas) == 2
        by_cuenta = {l.cuenta_contable_id: l.valor_movimiento for l in rf_lineas}
        assert by_cuenta[c_rf1.id] == Decimal("60.00")
        assert by_cuenta[c_rf2.id] == Decimal("40.00")
        debitos, creditos = _totales_dc(lineas)
        assert debitos == creditos == total

    def test_tipo_operacion_explicito_en_cabecera(self):
        doc, _, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tipo_operacion=ConceptoCompraChoices.COMPRAS,
            tot_retefuente=Decimal("50"),
            tot_reteica=Decimal("10"),
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            generar_lineas_terceros_retenciones(
                doc, doc.documentos_items.select_related("producto__tipo_inventario")
            )
        assert exc.value.code == "CTBEVT_017"

    def test_sin_tipo_operacion_lanza_ctbevt_014(self):
        doc, _, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.NINGUNO,
            tot_retefuente=Decimal("50"),
        )
        with pytest.raises(ContabilizarDocumentoReglaError) as exc:
            MotorReglasInventarioV1.generar_lineas(doc)
        assert exc.value.code == "CTBEVT_014"

    def test_nc_fv_invierte_naturaleza_y_hereda_cuenta_fv(self):
        """NC venta: misma cuenta FV, naturaleza invertida (D→C)."""
        doc, cuenta_rf, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("100"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        rf = next(
            l
            for l in resultado.lineas
            if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (l.observaciones or "")
        )
        assert rf.cuenta_contable_id == cuenta_rf.id
        assert rf.debito_credito == DebitoCreditoChoices.CREDITO

    def test_nd_fv_repite_naturaleza_y_hereda_cuenta_fv(self):
        """ND venta: misma cuenta FV, misma naturaleza (D)."""
        doc, cuenta_rf, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("100"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        rf = next(
            l
            for l in resultado.lineas
            if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (l.observaciones or "")
        )
        assert rf.cuenta_contable_id == cuenta_rf.id
        assert rf.debito_credito == DebitoCreditoChoices.DEBITO

    def test_nc_fc_invierte_naturaleza_y_hereda_cuenta_fc(self):
        """NC compra: misma cuenta FC, naturaleza invertida (C→D)."""
        doc, cuenta_rf, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.COMPRAS,
            tipo_operacion=ConceptoCompraChoices.COMPRAS,
            tot_retefuente=Decimal("80"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        rf = next(
            l
            for l in resultado.lineas
            if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (l.observaciones or "")
        )
        assert rf.cuenta_contable_id == cuenta_rf.id
        assert rf.debito_credito == DebitoCreditoChoices.DEBITO

    def test_nd_fc_repite_naturaleza_y_hereda_cuenta_fc(self):
        """ND compra: misma cuenta FC, misma naturaleza (C)."""
        doc, cuenta_rf, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.COMPRAS,
            tipo_operacion=ConceptoCompraChoices.COMPRAS,
            tot_retefuente=Decimal("80"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        rf = next(
            l
            for l in resultado.lineas
            if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (l.observaciones or "")
        )
        assert rf.cuenta_contable_id == cuenta_rf.id
        assert rf.debito_credito == DebitoCreditoChoices.CREDITO

    def test_nc_fv_reteica_tambien_invierte_misma_cuenta(self):
        doc, cuenta_rf, cuenta_ri = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("100"),
            tot_reteica=Decimal("40"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        assert len(resultado.lineas) == 2
        for l in resultado.lineas:
            assert l.debito_credito == DebitoCreditoChoices.CREDITO
            assert l.cuenta_contable_id in {cuenta_rf.id, cuenta_ri.id}

    def test_nd_fv_reteica_repite_misma_cuenta(self):
        doc, cuenta_rf, cuenta_ri = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("100"),
            tot_reteica=Decimal("40"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        assert len(resultado.lineas) == 2
        for l in resultado.lineas:
            assert l.debito_credito == DebitoCreditoChoices.DEBITO
            assert l.cuenta_contable_id in {cuenta_rf.id, cuenta_ri.id}

    def test_nc_fc_servicios_ambas_retenciones_invierten(self):
        doc, cuenta_rf, cuenta_ri = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
            es_declarante=False,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tipo_operacion=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("50"),
            tot_reteica=Decimal("20"),
        )
        resultado = generar_lineas_terceros_retenciones(
            doc, doc.documentos_items.select_related("producto__tipo_inventario")
        )
        assert len(resultado.lineas) == 2
        for l in resultado.lineas:
            assert l.debito_credito == DebitoCreditoChoices.DEBITO
            assert l.cuenta_contable_id in {cuenta_rf.id, cuenta_ri.id}


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestRetencionSoloGruposParametrizados:
    def test_fc_dos_grupos_solo_uno_con_param_asienta_rf_completa(self):
        """
        Un producto con grupo parametrizado y otro sin param: contabiliza RF
        solo contra el grupo con param (no error CTBEVT_016).
        """
        from ewoa.inventory.tests.factories import GrupoFactory

        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True, prefijo="MX")
        tipo_doc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            activo=True,
        )
        tipo_inv = TipoDeInventarioFactory(
            activo=True,
            es_servicio=True,
            controla_inventario=False,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
        )
        tarifa_iva = tarifa_iva_sin_impuesto()
        cuenta_proceso = _cuenta_detalle(cuenta_contable=_codigo_cuenta("61"))
        parametrizar_tipo_inventario_contabilidad(
            tipo_inventario=tipo_inv,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            tarifa_iva=tarifa_iva,
            cuenta_proceso=cuenta_proceso,
        )
        grupo_con = GrupoFactory()
        grupo_sin = GrupoFactory()
        producto_con = ProductoFactory(
            activo=True, tipo_inventario=tipo_inv, grupo=grupo_con
        )
        producto_sin = ProductoFactory(
            activo=True, tipo_inventario=tipo_inv, grupo=grupo_sin
        )
        cuenta_rf = _cuenta_detalle(cuenta_contable=_codigo_cuenta("2365"))
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo_con,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cuenta_retefuente_declarante=cuenta_rf,
            cuenta_retefuente_no_declarante=cuenta_rf,
        )
        user = UserFactory(is_superuser=True)
        tercero = TerceroFactory(activo=True, es_declarante=True)
        forma = FormaDePagoFactory(activo=True)
        FormaPagoCuentaContableFactory(
            forma_pago=forma,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cuenta_contable=_cuenta_detalle(cuenta_contable=_codigo_cuenta("2205")),
        )
        rf = Decimal("25.00")
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            forma_de_pago=forma,
            tot_gran_total=Decimal("2000"),
            tot_valor_retefuente=rf,
            tipo_operacion=ConceptoCompraChoices.SERVICIOS,
            usuario=user,
            anulado=False,
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        for i, (prod, base) in enumerate(
            (
                (producto_con, Decimal("1000")),
                (producto_sin, Decimal("1000")),
            ),
            start=1,
        ):
            DocumentoItemFactory(
                documento=doc,
                numero_item=i,
                bodega=bodega,
                producto=prod,
                centro_costo=CentroDeCostoFactory(activo=True),
                tercero=tercero,
                cantidad=1,
                costo_unitario=0,
                precio_unitario=float(base),
                tot_base=base,
                tot_valor_iva=Decimal("0"),
                impuesto_iva=tarifa_iva,
                tot_gran_total=base,
            )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        rf_lineas = [
            l
            for l in lineas
            if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
            or "retefuente" in (l.observaciones or "")
        ]
        assert len(rf_lineas) == 1
        assert rf_lineas[0].cuenta_contable_id == cuenta_rf.id
        assert rf_lineas[0].valor_movimiento == rf
        assert (rf_lineas[0].regla_motor or {}).get("grupo_id") == grupo_con.id


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestRetencionTarifaYBaseEnAsiento:
    def test_lineas_retencion_incluyen_tarifa_y_base(self):
        """Sin detalle fiscal: deriva base del ítem y tarifa = valor/base."""
        doc, _, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("100"),
            tot_reteica=Decimal("50"),
            total=Decimal("1000"),
        )
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        rf = next(
            l for l in lineas if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
        )
        ri = next(
            l for l in lineas if (l.regla_motor or {}).get("tipo_ret") == "reteica"
        )
        assert rf.base_tarifa_origen == Decimal("1000.000000")
        assert rf.tarifa_origen == Decimal("10.000000")
        assert rf.valor_tarifa_origen == Decimal("100.000000")
        # RF: base × tarifa% = valor
        assert (rf.base_tarifa_origen * rf.tarifa_origen / Decimal("100")).quantize(
            Decimal("0.01")
        ) == rf.valor_movimiento

        assert ri.base_tarifa_origen == Decimal("1000.000000")
        assert ri.tarifa_origen == Decimal("50.000000")  # por mil
        assert ri.valor_tarifa_origen == Decimal("50.000000")
        assert (ri.base_tarifa_origen * ri.tarifa_origen / Decimal("1000")).quantize(
            Decimal("0.01")
        ) == ri.valor_movimiento

        payload_rf = MotorReglasInventarioV1.linea_a_payload(rf, documento_ct_id=1)
        assert payload_rf["tarifa_origen"] == "10.000000"
        assert payload_rf["base_tarifa_origen"] == "1000.000000"
        assert payload_rf["valor_tarifa_origen"] == "100.000000"

    def test_lineas_retencion_usan_documento_impuesto(self):
        """Con ``inm_documento_impuesto``, tarifa/base del cálculo (no derivadas)."""
        from ewoa.inventory.models.documento_impuesto import (
            DocumentoImpuesto,
            OrigenDocumentoImpuestoChoices,
            TipoDocumentoImpuestoChoices,
        )

        doc, _, _ = _documento_con_retenciones(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            es_declarante=True,
            concepto_compra=ConceptoCompraChoices.SERVICIOS,
            tot_retefuente=Decimal("25000"),
            tot_reteica=Decimal("9660"),
            total=Decimal("1000000"),
        )
        item = doc.documentos_items.select_related("producto").first()
        grupo_id = item.producto.grupo_id
        DocumentoImpuesto.objects.create(
            documento=doc,
            tipo=TipoDocumentoImpuestoChoices.RETEFUENTE,
            grupo_id=grupo_id,
            base=Decimal("1000000"),
            porcentaje=Decimal("2.5"),
            valor=Decimal("25000"),
            origen=OrigenDocumentoImpuestoChoices.ORQUESTADOR,
            es_declarante=True,
        )
        DocumentoImpuesto.objects.create(
            documento=doc,
            tipo=TipoDocumentoImpuestoChoices.RETEICA,
            base=Decimal("1000000"),
            # Orquestador guarda % (9.66‰ → 0.966); asiento usa por mil.
            porcentaje=Decimal("0.966"),
            valor=Decimal("9660"),
            origen=OrigenDocumentoImpuestoChoices.EMPRESA,
            es_declarante=True,
        )

        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        rf = next(
            l for l in lineas if (l.regla_motor or {}).get("tipo_ret") == "retefuente"
        )
        ri = next(
            l for l in lineas if (l.regla_motor or {}).get("tipo_ret") == "reteica"
        )
        assert rf.tarifa_origen == Decimal("2.500000")
        assert rf.base_tarifa_origen == Decimal("1000000.000000")
        assert rf.valor_tarifa_origen == Decimal("25000.000000")
        assert ri.tarifa_origen == Decimal("9.660000")
        assert ri.base_tarifa_origen == Decimal("1000000.000000")
        assert ri.valor_tarifa_origen == Decimal("9660.000000")
