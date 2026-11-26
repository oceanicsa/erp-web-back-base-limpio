"""Pruebas paso 3 — reimputar retención en asiento CT tras ajuste manual."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.core.management import call_command

from ewoa.common.errors.errores_periodo import PeriodoClosedError
from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.services.documento_ct_service import recalcular_totales_documento
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    tarifa_iva_sin_impuesto,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    FormaPagoCuentaContableFactory,
    TipoInventarioRetencionCuentaContableFactory,
)
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.retenciones.reimputacion_retencion_service import (
    ReimputacionRetencionService,
)
from ewoa.inventory.services.retenciones.retencion_manual_service import (
    RetencionManualService,
)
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


def _cuenta(**kwargs):
    return cuenta_detalle_contabilidad(**kwargs)


def _doc_fv_con_ct(*, tot_rf: Decimal, tot_ri: Decimal = Decimal("0")):
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, prefijo="RI")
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
    cuenta_proceso = _cuenta(cuenta_contable=f"41{uuid4().hex[:4]}")
    cuenta_rf = _cuenta(cuenta_contable=f"1355{uuid4().hex[:8]}")
    cuenta_ri = _cuenta(cuenta_contable=f"1356{uuid4().hex[:8]}")
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        tarifa_iva=tarifa_iva,
        cuenta_proceso=cuenta_proceso,
    )
    producto = ProductoFactory = __import__(
        "ewoa.inventory.tests.factories", fromlist=["ProductoFactory"]
    ).ProductoFactory
    producto = producto(activo=True, tipo_inventario=tipo_inv)
    TipoInventarioRetencionCuentaContableFactory(
        grupo=producto.grupo,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_retefuente_declarante=cuenta_rf,
        cuenta_retefuente_no_declarante=cuenta_rf,
        cuenta_reteica_declarante=cuenta_ri,
        cuenta_reteica_no_declarante=cuenta_ri,
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True, es_declarante=True)
    forma = FormaDePagoFactory(activo=True)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=_cuenta(cuenta_contable=f"1305{uuid4().hex[:4]}"),
    )
    total = Decimal("1000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        forma_de_pago=forma,
        tot_gran_total=total,
        tot_valor_retefuente=tot_rf,
        tot_valor_reteica=tot_ri,
        tipo_operacion=ConceptoCompraChoices.SERVICIOS,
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

    lineas = MotorReglasInventarioV1.generar_lineas(doc)
    ct = DocumentoCtFactory(
        documento_inv_origen=doc,
        anio=2026,
        mes=6,
        dia=15,
        fecha_texto="2026-06-15",
        usuario=user,
        anulado=False,
    )
    for i, linea in enumerate(lineas, start=1):
        payload = MotorReglasInventarioV1.linea_a_payload(linea, ct.id)
        DocumentoCtItem.objects.create(
            documento=ct,
            numero_item=i,
            cuenta_contable_id=payload["cuenta_contable"],
            tercero_id=payload.get("tercero"),
            centro_costo_id=payload.get("centro_costo"),
            valor_movimiento=Decimal(payload["valor_movimiento"]),
            debito_credito=payload["debito_credito"],
            observaciones=payload.get("observaciones") or "",
            regla_motor=payload.get("regla_motor") or {},
        )
    recalcular_totales_documento(ct.pk)
    return doc, ct, user, cuenta_proceso


@pytest.mark.django_db
@pytest.mark.unit
class TestReimputacionRetencion:
    def test_reimputar_tras_manual_actualiza_retencion_no_proceso(self):
        doc, ct, user, cuenta_proceso = _doc_fv_con_ct(tot_rf=Decimal("100"))
        items_antes = list(DocumentoCtItem.objects.filter(documento=ct))
        proceso_antes = [
            i
            for i in items_antes
            if i.cuenta_contable_id == cuenta_proceso.id
            or (i.regla_motor or {}).get("capa") == "tipo_inventario"
        ]
        assert proceso_antes
        valor_proceso = proceso_antes[0].valor_movimiento

        RetencionManualService.aplicar_manual(
            user,
            doc.id,
            tot_valor_retefuente=Decimal("250"),
            tot_valor_reteica=Decimal("0"),
            motivo="Corrección param",
        )

        ct.refresh_from_db()
        items = list(DocumentoCtItem.objects.filter(documento=ct))
        rf = [
            i
            for i in items
            if (i.regla_motor or {}).get("capa") == "retencion"
            or "retencion" in (i.observaciones or "").lower()
            or "retención" in (i.observaciones or "").lower()
        ]
        assert len(rf) >= 1
        assert sum(i.valor_movimiento for i in rf) == Decimal("250")
        proceso_despues = [
            i
            for i in items
            if i.cuenta_contable_id == cuenta_proceso.id
            or (i.regla_motor or {}).get("capa") == "tipo_inventario"
        ]
        assert proceso_despues
        assert proceso_despues[0].valor_movimiento == valor_proceso
        assert ct.total_debitos == ct.total_creditos

    def test_periodo_cerrado_bloquea_reimputacion(self):
        doc, ct, user, _ = _doc_fv_con_ct(tot_rf=Decimal("100"))
        Periodo.objects.filter(anio=2026, mes=6).update(
            estado=EstadoPeriodoChoices.CERRADO
        )
        # Paso 3 siempre corre si hay CT: periodo cerrado bloquea el ajuste.
        with pytest.raises(PeriodoClosedError) as exc:
            RetencionManualService.aplicar_manual(
                user,
                doc.id,
                tot_valor_retefuente=Decimal("200"),
                tot_valor_reteica=Decimal("0"),
            )
        assert exc.value.detail["errors"][0]["code"] == "PER_007"
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("100")

    def test_manual_sin_asiento_omite_reimputacion(self):
        from ewoa.inventory.tests.factories import (
            DocumentoFactory,
            TipoDocumentoFactory,
        )

        PeriodoFactory(anio=2026, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            codigo=f"T{uuid4().hex[:10].upper()}",
        )
        user = UserFactory(is_superuser=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            fecha=date(2026, 3, 10),
            tot_valor_retefuente=Decimal("10"),
            tot_valor_reteica=Decimal("0"),
            usuario=user,
        )
        out = RetencionManualService.aplicar_manual(
            user,
            doc.id,
            tot_valor_retefuente=Decimal("200"),
            tot_valor_reteica=Decimal("0"),
        )
        assert out["data"]["tot_valor_retefuente"] == "200.000000"
        assert out["data"]["reimputacion"]["omitido"] is True
        assert out["data"]["reimputacion"]["motivo"] == "sin_asiento_previo"

    def test_sin_asiento_docinv_ret_005(self):
        from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
        from ewoa.inventory.tests.factories import (
            DocumentoFactory,
            TipoDocumentoFactory,
        )

        PeriodoFactory(anio=2026, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            codigo=f"T{uuid4().hex[:10].upper()}",
        )
        user = UserFactory(is_superuser=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            fecha=date(2026, 3, 10),
            tot_valor_retefuente=Decimal("10"),
            tot_valor_reteica=Decimal("0"),
            usuario=user,
        )
        with pytest.raises(DocumentoInvalidDataError) as exc:
            ReimputacionRetencionService.reimputar_asiento(doc)
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_RET_005"
