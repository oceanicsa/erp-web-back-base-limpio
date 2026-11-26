"""
Pruebas HU-CTB-002 F3 — consumidor y contabilización automática inventario.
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
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    producto_servicio_sin_inventario,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    TipoComprobanteConsecutivoFactory,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazContabilidadChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazContabilidadChoices,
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
    return cuenta_detalle_contabilidad(**kwargs)


def _user_contabilidad() -> object:
    user = UserFactory(is_superuser=True)
    user.empresa_id = 1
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


def _setup_documento_contabilizable(user):
    uid = uuid4().hex[:3]
    producto_uid = uuid4().hex
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    forma = FormaDePagoFactory(activo=True)
    bodega = BodegaFactory(
        activo=True,
        prefijo=f"F{uid}",
        descripcion=f"Bodega ctb {producto_uid[:8]}",
    )
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        es_documento_electronico=False,
        activo=True,
    )
    tipo_ctb = TipoComprobante.objects.create(
        codigo=f"T{uid}",
        descripcion=f"Factura venta auto {uid}",
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=tipo_doc,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=bodega)
    cuenta_fp = _cuenta_detalle(cuenta_contable=f"1305{uuid4().hex[:4]}")
    tipo_inventario = TipoDeInventarioFactory(
        descripcion=f"ctb tipo inv {producto_uid}",
        activo=True,
        es_servicio=True,
        controla_inventario=False,
    )
    producto, tarifa_iva = producto_servicio_sin_inventario(
        tipo_inventario=tipo_inventario,
        codigo=producto_uid,
    )
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=producto.tipo_inventario,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        tarifa_iva=tarifa_iva,
    )
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_fp,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        numero_documento=22442,
        fecha=date(2026, 6, 15),
        tercero=TerceroFactory(activo=True),
        tot_gran_total=Decimal("1000"),
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        usuario=user,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=producto,
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=doc.tercero,
        cantidad=1,
        costo_unitario=0,
        precio_unitario=1000.0,
        tot_base=Decimal("1000"),
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa_iva,
        tot_gran_total=Decimal("1000"),
    )
    return doc, tipo_ctb


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorReglasInventarioV1:
    def test_genera_lineas_cuadradas_factura_venta(self, tenant_db_default):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        lineas = MotorReglasInventarioV1.generar_lineas(doc)
        assert len(lineas) == 2
        debitos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "D")
        creditos = sum(l.valor_movimiento for l in lineas if l.debito_credito == "C")
        assert debitos == creditos == Decimal("1000")


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizarDocumentoService:
    def test_procesar_envelope_crea_documento_ct(self, tenant_db_default):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        correlation = f"inv-doc-{doc.id}-cerrar"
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
        ) as mock_notif_ok:
            resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

        assert resultado["procesado"] is True
        mock_notif_ok.assert_called_once()
        assert (
            mock_notif_ok.call_args.args[1]["documento_ct_id"]
            == resultado["documento_ct_id"]
        )

        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        documento_ct = DocumentoCt.objects.get(documento_inv_origen_id=doc.id)
        assert documento_ct.prefijo == doc.prefijo
        assert documento_ct.numero_documento == doc.numero_documento
        assert documento_ct.anio == doc.fecha.year
        assert documento_ct.mes == doc.fecha.month
        assert documento_ct.dia == doc.fecha.day
        assert documento_ct.anulado is False
        assert documento_ct.items.count() >= 2
        assert documento_ct.total_debitos == documento_ct.total_creditos
        for item in documento_ct.items.all():
            assert item.observaciones == documento_ct.observaciones

        evento = EventoCola.objects.get(correlation_id=correlation)
        assert evento.estado == EstadoEventoColaChoices.COMPLETADO

    def test_idempotente_no_duplica_asiento(self, tenant_db_default):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            correlation_id=f"inv-doc-{doc.id}-cerrar-dup",
        )
        with patch(
            "ewoa.contabilidad.services.contabilizar_documento_service."
            "ContabilizarDocumentoService._notificar_exito_si_aplica"
        ) as mock_notif_ok:
            ContabilizarDocumentoService.procesar_envelope(envelope)
            ContabilizarDocumentoService.procesar_envelope(envelope)
        assert DocumentoCt.objects.filter(documento_inv_origen_id=doc.id).count() == 1
        assert mock_notif_ok.call_count == 2
        assert not mock_notif_ok.call_args_list[0].args[1].get("idempotente")
        assert mock_notif_ok.call_args_list[1].args[1]["idempotente"] is True

    def test_fallo_regla_marca_pendiente_contabilidad(self, tenant_db_default):
        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        # Sin parametrización forma de pago → CTBEVT_002
        from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
            FormaPagoCuentaContable,
        )

        FormaPagoCuentaContable.objects.filter(
            forma_pago_id=doc.forma_de_pago_id,
        ).delete()
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            correlation_id=f"inv-doc-{doc.id}-fallo",
        )
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=envelope.correlation_id,
            stream="erp_events:contabilidad",
            payload=envelope.payload,
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )

        with patch(
            "ewoa.contabilidad.services.contabilizar_documento_service.notificar_pendiente_contabilidad"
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
        kwargs = mock_notif.call_args.kwargs
        assert kwargs["documento_id"] == doc.id
        assert kwargs["origen"] == ORIGEN_INVENTORY
        assert kwargs["codigo_error"] == "CTBEVT_002"

    def test_fallo_regla_revierte_si_get_company_db_name_falla_en_registro(
        self, tenant_db_default
    ):
        """
        Si get_company_db_name falla al registrar el fallo, el doc no debe quedar en
        EN_PROCESO (usa alias del request/worker actual).
        """
        from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
            FormaPagoCuentaContable,
        )
        from ewoa.core.services.company_db_resolver import (
            get_company_db_name as real_get,
        )

        user = _user_contabilidad()
        doc, _ = _setup_documento_contabilizable(user)
        doc.estado_interfaz_contabilidad = EstadoInterfazContabilidadChoices.EN_PROCESO
        doc.save(update_fields=["estado_interfaz_contabilidad"])
        FormaPagoCuentaContable.objects.filter(
            forma_pago_id=doc.forma_de_pago_id,
        ).delete()
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={"origen": ORIGEN_INVENTORY, "documento_id": doc.id},
            correlation_id=f"inv-doc-{doc.id}-fallo-alias",
        )
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=envelope.correlation_id,
            stream="erp_events:contabilidad",
            payload=envelope.payload,
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )

        calls = {"n": 0}

        def flaky_get(tenant_id):
            calls["n"] += 1
            if calls["n"] == 1:
                return real_get(tenant_id) or "default"
            return None

        with (
            patch(
                "ewoa.contabilidad.services.contabilizar_documento_service."
                "get_company_db_name",
                side_effect=flaky_get,
            ),
            patch(
                "ewoa.contabilidad.services.contabilizar_documento_service."
                "notificar_pendiente_contabilidad"
            ),
        ):
            resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

        assert resultado["procesado"] is False
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
        )


MODULO_MANUAL = (
    "ewoa.contabilidad.services.contabilizar_documento_manual_service."
    "_modulo_contabilidad_activo"
)


def _documento_listo_para_contabilizar_manual(user):
    doc, _tipo = _setup_documento_contabilizable(user)
    doc.estado_edicion = EstadoEdicionChoices.EDICION_CERRADA
    doc.estado_interfaz_contabilidad = EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
    doc.save(update_fields=["estado_edicion", "estado_interfaz_contabilidad"])
    return doc


@pytest.fixture
def _plan_facturacion_documento_api():
    with (
        patch(
            "ewoa.core.permissions.plan_permissions."
            "PlanActivoPermission.has_permission",
            return_value=True,
        ),
        patch(
            "ewoa.core.permissions.plan_permissions."
            "RequireModuloFacturacionPermission.has_permission",
            return_value=True,
        ),
    ):
        yield


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizarDocumentoManualApi:
    @pytest.mark.usefixtures("_plan_facturacion_documento_api")
    def test_post_exito_y_segundo_no_duplica(self, api_client):
        user = _user_contabilidad()
        doc = _documento_listo_para_contabilizar_manual(user)
        api_client.force_authenticate(user=user)
        url = f"/api/inventario/documentos-inv/{doc.id}/contabilizar/"

        with patch(MODULO_MANUAL, return_value=True):
            respuesta = api_client.post(url)
            repetido = api_client.post(url)

        assert respuesta.status_code == 200
        assert respuesta.data["data"]["estado_contabilizacion"] == "contabilizado"
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        assert DocumentoCt.objects.filter(documento_inv_origen_id=doc.id).count() == 1
        from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola

        evento = EventoCola.objects.filter(
            referencia_id=doc.id,
            correlation_id=f"inv-doc-{doc.id}-manual",
        ).first()
        assert evento is not None
        assert evento.estado == EstadoEventoColaChoices.COMPLETADO
        assert repetido.status_code == 409
        assert DocumentoCt.objects.filter(documento_inv_origen_id=doc.id).count() == 1

    @pytest.mark.usefixtures("_plan_facturacion_documento_api")
    def test_post_error_regla_mantiene_pendiente(self, api_client):
        from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
            FormaPagoCuentaContable,
        )

        user = _user_contabilidad()
        doc = _documento_listo_para_contabilizar_manual(user)
        FormaPagoCuentaContable.objects.filter(
            forma_pago_id=doc.forma_de_pago_id,
        ).delete()
        api_client.force_authenticate(user=user)
        url = f"/api/inventario/documentos-inv/{doc.id}/contabilizar/"

        with patch(MODULO_MANUAL, return_value=True):
            respuesta = api_client.post(url)

        assert respuesta.status_code == 400
        assert respuesta.data["mensaje"]
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
        )
        assert not DocumentoCt.objects.filter(documento_inv_origen_id=doc.id).exists()

    @pytest.mark.usefixtures("_plan_facturacion_documento_api")
    def test_post_ia_por_revisar_responde_pendiente(self, api_client):
        user = _user_contabilidad()
        doc = _documento_listo_para_contabilizar_manual(user)
        api_client.force_authenticate(user=user)
        url = f"/api/inventario/documentos-inv/{doc.id}/contabilizar/"

        with patch(MODULO_MANUAL, return_value=True), patch.object(
            ContabilizarDocumentoService,
            "contabilizar_documento_inventario",
            return_value={"procesado": False, "por_revisar": True},
        ):
            respuesta = api_client.post(url)

        assert respuesta.status_code == 200
        assert respuesta.data["data"]["estado_contabilizacion"] == "pendiente"
        assert respuesta.data["data"]["por_revisar_ia"] is True
        assert respuesta.data["data"]["puede_contabilizar"] is True
        assert respuesta.data["data"]["documento_ct_id"] is None
        assert "asistente" in respuesta.data["mensaje"].lower()
        assert not DocumentoCt.objects.filter(documento_inv_origen_id=doc.id).exists()

    @pytest.mark.usefixtures("_plan_facturacion_documento_api")
    def test_post_desde_en_proceso_permite_reintento(self, api_client):
        user = _user_contabilidad()
        doc = _documento_listo_para_contabilizar_manual(user)
        doc.estado_interfaz_contabilidad = EstadoInterfazContabilidadChoices.EN_PROCESO
        doc.save(update_fields=["estado_interfaz_contabilidad"])
        api_client.force_authenticate(user=user)
        url = f"/api/inventario/documentos-inv/{doc.id}/contabilizar/"

        with patch(MODULO_MANUAL, return_value=True):
            respuesta = api_client.post(url)

        assert respuesta.status_code == 200
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
