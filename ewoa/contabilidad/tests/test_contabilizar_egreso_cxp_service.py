"""
Pruebas HU-CTB-002 F5 — consumidor y contabilización automática CxP.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXP,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.motor_reglas_contables.cxp_v1 import MotorReglasCxpV1
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    PlanDeCuentasFactory,
    TipoComprobanteConsecutivoFactory,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.cxp.models import (
    DocumentoCxp,
    EgresoCuentaBancaria,
    EgresoObligacionPagada,
    EgresoPago,
)
from ewoa.cxp.models.egreso_pago import EstadoInterfazContabilidadChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

PATCH_TENANT_DB = (
    "ewoa.contabilidad.services.contabilizar_documento_service.get_company_db_name"
)


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


@pytest.fixture
def tenant_db_default():
    with patch(PATCH_TENANT_DB, return_value="default"):
        yield


def _cuenta_detalle(**kwargs):
    suffix = kwargs.pop("suffix", uuid4().hex[:4])
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "cuenta_contable": f"2205{suffix}",
        "activo": True,
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def _user_contabilidad() -> object:
    user = UserFactory(is_superuser=True)
    for codename in (
        "add_documentoct",
        "change_documentoct",
        "add_documentoctitem",
        "change_documentoctitem",
    ):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="contabilidad",
        )
        user.user_permissions.add(perm)
    return user


def _setup_egreso_contabilizable(user):
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    forma = FormaDePagoFactory(activo=True)
    forma_pago = FormaDePagoFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="CE")
    tercero = TerceroFactory(activo=True)
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_ctb = TipoComprobante.objects.create(
        codigo="CE01",
        descripcion="Comprobante egreso auto",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
        cxp_comprobante_de_egreso=True,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=bodega)
    cuenta_banco = _cuenta_detalle(cuenta_contable=f"1110{uuid4().hex[:4]}")
    cuenta_cxp = _cuenta_detalle(cuenta_contable=f"2205{uuid4().hex[:4]}")
    FormaPagoCuentaContableFactory(
        forma_pago=forma_pago,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cuenta_contable=cuenta_banco,
    )
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cuenta_contable=cuenta_cxp,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        tercero=tercero,
        fecha=date(2026, 6, 10),
        prefijo="FC",
        numero_documento=80,
        anulado=False,
    )
    DocumentoCxp.objects.create(
        documento=documento,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 6, 30),
        valor_obligacion=Decimal("800"),
        saldo=Decimal("800"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=1,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        descripcion="Pago proveedor",
        usuario=user,
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
    )
    EgresoCuentaBancaria.objects.create(
        egreso_pago=egreso,
        forma_pago=forma_pago,
        valor_pagado=Decimal("800"),
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=documento,
        valor_pagado=Decimal("800"),
    )
    return egreso, tipo_ctb


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorReglasCxpV1:
    def test_genera_lineas_cuadradas_egreso_pago_obligacion(self, tenant_db_default):
        user = _user_contabilidad()
        egreso, _ = _setup_egreso_contabilizable(user)
        lineas = MotorReglasCxpV1.generar_lineas(egreso)
        assert len(lineas) == 2
        debitos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "D")
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "C")
        assert debitos == creditos == Decimal("800")

    def test_genera_lineas_cuadradas_egreso_mixto_saldo_inicial(
        self, tenant_db_default
    ):
        user = _user_contabilidad()
        egreso, _ = _setup_egreso_contabilizable(user)
        tercero = egreso.tercero
        forma = (
            egreso.obligaciones_pagadas.select_related("documento")
            .first()
            .documento.forma_de_pago
        )
        tipo_sicxp = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXP,
            activo=True,
        )
        doc_sicxp = DocumentoFactory(
            tipo_de_documento=tipo_sicxp,
            forma_de_pago=forma,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="SI",
            numero_documento=81,
            anulado=False,
        )
        DocumentoCxp.objects.create(
            documento=doc_sicxp,
            forma_de_pago=forma,
            fecha_vencimiento=date(2026, 6, 30),
            valor_obligacion=Decimal("150"),
            saldo=Decimal("150"),
        )
        EgresoObligacionPagada.objects.create(
            egreso_pago=egreso,
            documento=doc_sicxp,
            valor_pagado=Decimal("150"),
        )
        mov = egreso.cuentas_bancarias.first()
        mov.valor_pagado = Decimal(mov.valor_pagado or 0) + Decimal("150")
        mov.save(update_fields=["valor_pagado"])

        lineas = MotorReglasCxpV1.generar_lineas(egreso)
        tesoreria = [
            ln
            for ln in lineas
            if ln.observaciones == "Tesorería egreso CxP" and ln.valor_movimiento > 0
        ]
        assert len(tesoreria) == 1
        assert tesoreria[0].valor_movimiento == Decimal("800")
        debitos = sum(
            l.valor_movimiento
            for l in lineas
            if l.debito_credito == "D" and l.valor_movimiento > 0
        )
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "C")
        assert debitos == creditos == Decimal("800")


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizarEgresoCxpService:
    def test_procesar_envelope_crea_documento_ct(self, tenant_db_default):
        user = _user_contabilidad()
        egreso, _ = _setup_egreso_contabilizable(user)
        correlation = f"cxp-comprobante_egreso-{egreso.id}"
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=correlation,
            stream="erp_events:contabilidad",
            payload={
                "origen": ORIGEN_CXP,
                "documento_id": egreso.id,
                "tipo_documento_egreso": "comprobante_egreso",
            },
            origen=ORIGEN_CXP,
            referencia_id=egreso.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_CXP,
                "documento_id": egreso.id,
                "tipo_documento_egreso": "comprobante_egreso",
            },
            correlation_id=correlation,
        )

        resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

        assert resultado["procesado"] is True
        egreso.refresh_from_db()
        assert (
            egreso.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        documento_ct = DocumentoCt.objects.get(comp_egreso_origen_id=egreso.id)
        assert documento_ct.prefijo == egreso.bodega.prefijo
        assert documento_ct.numero_documento == egreso.numero_egreso
        assert documento_ct.anio == egreso.fecha.year
        assert documento_ct.mes == egreso.fecha.month
        assert documento_ct.dia == egreso.fecha.day
        assert documento_ct.items.count() == 2
        assert documento_ct.total_debitos == documento_ct.total_creditos
