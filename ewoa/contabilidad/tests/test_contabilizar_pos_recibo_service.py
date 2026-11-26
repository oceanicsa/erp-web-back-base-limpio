"""Pruebas HU-CTB-002 F6 — consumidor y contabilización automática POS."""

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
    ORIGEN_POS,
    TIPO_RECIBO_POS_INGRESO,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.pos_recibo_cuenta_contable import (
    PosReciboCuentaContable,
    TipoReciboPosCuentaContableChoices,
)
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.motor_reglas_contables.pos_v1 import MotorReglasPosV1
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    PlanDeCuentasFactory,
    TipoComprobanteConsecutivoFactory,
)
from ewoa.core.queue import EventEnvelope
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import BodegaFactory, FormaDePagoFactory
from ewoa.pos.models.recibos_ingreso_egreso import (
    EstadoInterfazContabilidadChoices,
    PosReciboIngreso,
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
        "cuenta_contable": f"1105{suffix}",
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


def _setup_recibo_pos_contabilizable():
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True, prefijo="POS")
    forma = FormaDePagoFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    user = _user_contabilidad()
    cuenta_caja = _cuenta_detalle(cuenta_contable=f"1105{uuid4().hex[:4]}")
    cuenta_contra = _cuenta_detalle(cuenta_contable=f"4295{uuid4().hex[:4]}")
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_caja,
    )
    PosReciboCuentaContable.objects.create(
        tipo_recibo=TipoReciboPosCuentaContableChoices.INGRESO,
        cuenta_contable=cuenta_contra,
    )
    tipo_ctb = TipoComprobante.objects.create(
        codigo="RI01",
        descripcion="Recibo ingreso POS",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
        pos_recibo_ingreso=True,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=bodega)
    recibo = PosReciboIngreso.objects.create(
        bodega=bodega,
        numero=1,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        forma_de_pago=forma,
        valor=Decimal("500"),
        anulado=False,
        usuario=user,
    )
    return recibo, cuenta_caja, cuenta_contra


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizarPosReciboService:
    def test_motor_genera_dos_lineas_cuadradas(self):
        recibo, cuenta_caja, cuenta_contra = _setup_recibo_pos_contabilizable()
        lineas = MotorReglasPosV1.generar_lineas_ingreso(recibo)
        assert len(lineas) == 2
        assert lineas[0].cuenta_contable_id == cuenta_caja.pk
        assert lineas[0].debito_credito == "D"
        assert lineas[1].cuenta_contable_id == cuenta_contra.pk
        assert lineas[1].debito_credito == "C"
        assert lineas[0].valor_movimiento == Decimal("500")

    def test_procesar_envelope_crea_documento_ct(self, tenant_db_default):
        recibo, _, _ = _setup_recibo_pos_contabilizable()
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_POS,
                "documento_id": recibo.pk,
                "tipo_recibo_pos": TIPO_RECIBO_POS_INGRESO,
            },
            correlation_id=f"pos-ingreso-{recibo.pk}",
        )
        resultado = ContabilizarDocumentoService.procesar_envelope(envelope)
        assert resultado["procesado"] is True
        recibo.refresh_from_db()
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        ct = DocumentoCt.objects.get(pos_recibo_ingreso_origen_id=recibo.pk)
        assert ct.items.count() == 2
        assert ct.total_debitos == ct.total_creditos == Decimal("500")
