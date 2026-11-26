"""
ContabilizarDocumentoService — FC modo Gastos (HU-04 integración).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_INVENTORY,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.gasto_cuenta_contable import GastoCuentaContable
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    TipoComprobanteConsecutivoFactory,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoInterfazContabilidadChoices,
    EstadoPagoChoices,
    ModoDetalleDocumentoChoices,
)
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazContabilidadChoices,
)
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


def _user_contabilidad():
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


def _setup_fc_gasto(*, parametrizar: bool):
    uid = uuid4().hex[:3]
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    user = _user_contabilidad()
    forma = FormaDePagoFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo=f"G{uid}")
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        modo_interfaz_contabilidad=(
            ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
        ),
        activo=True,
    )
    tipo_ctb = TipoComprobante.objects.create(
        codigo=f"C{uid}",
        descripcion=f"FC gastos auto {uid}",
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=tipo_doc,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=bodega)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cuenta_contable=cuenta_detalle_contabilidad(
            cuenta_contable=f"2205{uuid4().hex[:4]}"
        ),
    )
    gasto = Gasto.objects.create(
        codigo=f"CG{uid}{uuid4().hex[:4]}",
        nombre=f"Gasto ctb {uid}{uuid4().hex[:4]}",
        activo=True,
    )
    if parametrizar:
        GastoCuentaContable.objects.create(
            gasto=gasto,
            cuenta_contable_gasto=cuenta_detalle_contabilidad(
                cuenta_contable=f"5135{uuid4().hex[:4]}"
            ),
            cuenta_contable_contrapartida=cuenta_detalle_contabilidad(
                cuenta_contable=f"2205{uuid4().hex[:4]}"
            ),
        )

    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=TerceroFactory(activo=True),
        tot_gran_total=Decimal("100000"),
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        usuario=user,
        anulado=False,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        modo_detalle=ModoDetalleDocumentoChoices.GASTO,
    )
    GastoDocumento.objects.create(
        documento=doc,
        gasto=gasto,
        valor_base=Decimal("100000"),
        valor_total=Decimal("100000"),
    )
    return doc


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizarDocumentoGastos:  # pylint: disable=redefined-outer-name
    def test_exito_crea_documento_ct_y_interfaza(self, tenant_db_default):
        doc = _setup_fc_gasto(parametrizar=True)
        correlation = f"inv-gasto-{doc.id}-cerrar"
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=correlation,
            stream="erp_events:contabilidad",
            payload={
                "origen": ORIGEN_INVENTORY,
                "documento_id": doc.id,
                "momento": "cerrar",
            },
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_INVENTORY,
                "documento_id": doc.id,
                "momento": "cerrar",
            },
            correlation_id=correlation,
        )

        with patch(
            "ewoa.contabilidad.services.contabilizar_documento_service."
            "ContabilizarDocumentoService._notificar_exito_si_aplica"
        ):
            resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

        assert resultado["procesado"] is True
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        documento_ct = DocumentoCt.objects.get(documento_inv_origen_id=doc.id)
        assert documento_ct.items.count() >= 2
        assert documento_ct.total_debitos == documento_ct.total_creditos

    def test_sin_regla_queda_pendiente_y_notifica(self, tenant_db_default):
        doc = _setup_fc_gasto(parametrizar=False)
        correlation = f"inv-gasto-{doc.id}-fallo"
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            correlation_id=correlation,
        )
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=correlation,
            stream="erp_events:contabilidad",
            payload=envelope.payload,
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )

        with patch(
            "ewoa.contabilidad.services.contabilizar_documento_service."
            "notificar_pendiente_contabilidad"
        ) as mock_notif:
            resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

        assert resultado["procesado"] is False
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
        )
        assert not DocumentoCt.objects.filter(documento_inv_origen_id=doc.id).exists()
        mock_notif.assert_called_once()
        assert mock_notif.call_args.kwargs.get("codigo_error") == "CTBEVT_070"
