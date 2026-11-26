"""Pruebas HU-CTB-002 F2 — publicador contabilidad desde inventario."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    MOMENTO_CERRAR,
    MOMENTO_PAGAR,
    ORIGEN_INVENTORY,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazContabilidadChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazContabilidadChoices,
    ModoInterfazCxcChoices,
    ModoInterfazCxpChoices,
)
from ewoa.inventory.services.documento_interfaz_contabilidad_service import (
    DocumentoInterfazContabilidadService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    FormaDePagoPlazoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

PATCH_MODULO = (
    "ewoa.inventory.services.documento_interfaz_contabilidad_service."
    "empresa_tiene_modulo_contabilidad"
)
PATCH_EMPRESA = (
    "ewoa.inventory.services.documento_interfaz_contabilidad_service."
    "_resolver_empresa_id"
)
PATCH_PUBLISH = "ewoa.core.queue.outbox.EventPublisher.publish"


@pytest.fixture
def on_commit_flush():
    """Captura ``on_commit`` y expone ``flush()`` para ejecutarlos en el test."""
    callbacks: list = []

    def _capture(func):
        callbacks.append(func)

    def _flush():
        pending = list(callbacks)
        callbacks.clear()
        for callback in pending:
            callback()

    with patch("django.db.transaction.on_commit", side_effect=_capture):
        yield _flush


def _grant(user, app_label: str, model: str, codename: str) -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label=app_label,
        content_type__model=model,
    )
    user.user_permissions.add(perm)


def _user_con_permisos() -> object:
    user = UserFactory()
    _grant(user, "inventory", "documento", "change_documento")
    _grant(user, "inventory", "documentopago", "add_documentopago")
    return user


def _add_item(documento) -> None:
    DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        bodega=BodegaFactory(activo=True),
        producto=ProductoFactory(activo=True),
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=TerceroFactory(activo=True),
        cantidad=1,
        costo_unitario=1000.0,
        precio_unitario=1000.0,
    )


@pytest.fixture
def empresa_contabilidad():
    with (
        patch(PATCH_EMPRESA, return_value=7),
        patch(PATCH_MODULO, return_value=True),
    ):
        yield


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestDocumentoInterfazContabilidadService:
    def test_encola_al_cerrar_marca_en_proceso(
        self, empresa_contabilidad, on_commit_flush
    ):
        tipo = TipoDocumentoFactory(
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
        )
        _add_item(doc)

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_CERRAR
            )
            on_commit_flush()

        doc.refresh_from_db()
        assert result["aplica"] is True
        assert result["encolado"] is True
        assert "evento_cola_id" in result
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        mock_publish.assert_called_once()
        stream, envelope = mock_publish.call_args[0]
        assert envelope.event_type == EVENT_CONTABILIZAR_DOCUMENTO
        assert envelope.tenant_id == 7
        assert envelope.payload == {
            "origen": ORIGEN_INVENTORY,
            "documento_id": doc.id,
            "momento": MOMENTO_CERRAR,
        }
        assert stream

        evento = EventoCola.objects.get(pk=result["evento_cola_id"])
        assert evento.dominio == DOMINIO_CONTABILIDAD
        assert evento.origen == ORIGEN_INVENTORY
        assert evento.referencia_id == doc.id
        assert evento.estado == EstadoEventoColaChoices.PUBLICADO

    def test_fallo_encolado_no_propaga_y_registra_evento(
        self, empresa_contabilidad, on_commit_flush
    ):
        tipo = TipoDocumentoFactory(
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
        )
        _add_item(doc)

        with (
            patch(
                "ewoa.core.queue.interfaz_contabilidad_outbox."
                "EventOutboxService.registrar_y_publicar_on_commit",
                side_effect=RuntimeError("fallo simulado encolado"),
            ),
            patch(
                "ewoa.core.queue.interfaz_contabilidad_outbox."
                "notificar_fallo_encolado_contabilidad"
            ) as mock_notif,
        ):
            result = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_CERRAR
            )
            on_commit_flush()

        doc.refresh_from_db()
        assert result["encolado"] is False
        assert result["motivo"] == "error_encolado"
        assert result["evento_cola_id"] is not None
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        evento = EventoCola.objects.get(pk=result["evento_cola_id"])
        assert evento.estado == EstadoEventoColaChoices.PUBLICACION_FALLIDA
        assert "fallo simulado" in evento.ultimo_error
        mock_notif.assert_called_once()
        assert mock_notif.call_args.kwargs["documento_id"] == doc.id
        assert mock_notif.call_args.kwargs["evento_cola_id"] == evento.pk

    def test_no_encola_sin_modulo_contabilidad(self):
        tipo = TipoDocumentoFactory(
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        )
        doc = DocumentoFactory(tipo_de_documento=tipo)
        _add_item(doc)

        with (
            patch(PATCH_EMPRESA, return_value=7),
            patch(PATCH_MODULO, return_value=False),
            patch(PATCH_PUBLISH) as mock_publish,
        ):
            result = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_CERRAR
            )

        doc.refresh_from_db()
        assert result["motivo"] == "sin_modulo_contabilidad"
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        mock_publish.assert_not_called()

    def test_no_reencola_si_ya_en_proceso(self, empresa_contabilidad):
        tipo = TipoDocumentoFactory(
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        )
        _add_item(doc)

        with patch(PATCH_PUBLISH) as mock_publish:
            result = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_CERRAR
            )

        assert result["motivo"] == "estado_interfaz_no_pendiente"
        mock_publish.assert_not_called()

    def test_encola_al_pagar_solo_si_documento_pagado(
        self, empresa_contabilidad, on_commit_flush
    ):
        tipo = TipoDocumentoFactory(
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
        )
        _add_item(doc)

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            sin_pagar = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_PAGAR
            )
            assert sin_pagar["motivo"] == "documento_no_pagado"
            mock_publish.assert_not_called()

            doc.estado_pago = EstadoPagoChoices.PAGADO
            doc.save(update_fields=["estado_pago"])
            ok = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_PAGAR
            )
            on_commit_flush()

        assert ok["encolado"] is True
        mock_publish.assert_called_once()
        evento = EventoCola.objects.get(pk=ok["evento_cola_id"])
        assert evento.dominio == DOMINIO_CONTABILIDAD

    def test_encola_fc_solo_activo_fijo_sin_items_producto(
        self, empresa_contabilidad, on_commit_flush
    ):
        """HU-AF-05: FC solo con ActivoFijoDocumento debe publicar evento."""
        from ewoa.contabilidad.models.activo_fijo import ActivoFijo
        from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
        from ewoa.contabilidad.tests.factories import ReglaDepreciacionActivoFijoFactory

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
            estado_pago=EstadoPagoChoices.PAGADO,
            tot_gran_total=Decimal("1190000"),
        )
        assert not doc.documentos_items.exists()
        user = UserFactory(is_superuser=True)
        tipo_af = ReglaDepreciacionActivoFijoFactory(activo=True)
        activo = ActivoFijo.objects.create(
            codigo="AFTEST01",
            descripcion="Activo test puente",
            regla_depreciacion=tipo_af,
            vida_util=120,
            activo=True,
            created_by=user,
            updated_by=user,
        )
        ActivoFijoDocumento.objects.create(
            documento=doc,
            activo_fijo=activo,
            bodega=BodegaFactory(activo=True),
            cantidad=Decimal("1"),
            valor_unitario=Decimal("1000000"),
            porcentaje_iva=Decimal("19"),
            valor_iva=Decimal("190000"),
            descuento_porcentaje=Decimal("0"),
            descuento_valor=Decimal("0"),
            descuento_total=Decimal("0"),
            valor_total=Decimal("1190000"),
        )

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_PAGAR
            )
            on_commit_flush()

        assert result["aplica"] is True
        assert result["encolado"] is True
        mock_publish.assert_called_once()
        doc.refresh_from_db()
        assert (
            doc.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.EN_PROCESO
        )

    def test_encola_fc_solo_gastos_sin_items_producto(
        self, empresa_contabilidad, on_commit_flush
    ):
        """HU-04: FC solo con GastoDocumento debe publicar evento."""
        from ewoa.inventory.models.documentos import ModoDetalleDocumentoChoices
        from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
        from ewoa.inventory.models.gasto_documento import GastoDocumento

        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
            estado_pago=EstadoPagoChoices.PAGADO,
            modo_detalle=ModoDetalleDocumentoChoices.GASTO,
            tot_gran_total=Decimal("119000"),
        )
        assert not doc.documentos_items.exists()
        cat = CategoriaGasto.objects.create(
            codigo="TST", nombre="Test puente", activo=True
        )
        gasto = Gasto.objects.create(
            codigo="GTPUENTE",
            nombre="Gasto puente",
            categoria=cat,
            activo=True,
        )
        GastoDocumento.objects.create(
            documento=doc,
            gasto=gasto,
            valor_base=Decimal("100000"),
            porcentaje_iva=Decimal("19"),
            valor_iva=Decimal("19000"),
            porcentaje_consumo=Decimal("0"),
            valor_consumo=Decimal("0"),
            valor_total=Decimal("119000"),
        )

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = DocumentoInterfazContabilidadService.encolar_si_aplica(
                None, doc, momento=MOMENTO_PAGAR
            )
            on_commit_flush()

        assert result["aplica"] is True
        assert result["encolado"] is True
        mock_publish.assert_called_once()


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestDocumentoServiceHooksContabilidad:
    def test_cerrar_edicion_respuesta_incluye_contabilidad(
        self, empresa_contabilidad, on_commit_flush
    ):
        user = _user_con_permisos()
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        tipo = TipoDocumentoFactory(
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
            modo_interfaz_cxc=ModoInterfazCxcChoices.SIN_INTERFAZ,
            modo_interfaz_cxp=ModoInterfazCxpChoices.SIN_INTERFAZ,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            fecha=date(2026, 6, 10),
            tercero=TerceroFactory(activo=True),
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            tot_gran_total=Decimal("1000"),
            anulado=False,
        )
        _add_item(doc)

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            out = DocumentoService.cerrar_edicion(user, doc.id)
            on_commit_flush()

        doc.refresh_from_db()
        assert out["data"]["estado_interfaz_contabilidad"] == int(
            EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        assert out["data"]["contabilidad"]["encolado"] is True
        assert EventoCola.objects.filter(
            dominio=DOMINIO_CONTABILIDAD,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        ).exists()
        mock_publish.assert_called_once()

    def test_pagar_documento_modo_al_pagar_encola(
        self, empresa_contabilidad, on_commit_flush
    ):
        user = _user_con_permisos()
        _grant(user, "inventory", "documentopago", "delete_documentopago")
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
            modo_interfaz_cxc=ModoInterfazCxcChoices.SIN_INTERFAZ,
            modo_interfaz_cxp=ModoInterfazCxpChoices.SIN_INTERFAZ,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            fecha=date(2026, 6, 10),
            tercero=TerceroFactory(activo=True),
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            tot_gran_total=Decimal("1000"),
            anulado=False,
        )
        _add_item(doc)

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            out = DocumentoService.pagar_documento(
                user,
                doc.id,
                {"pagos": [{"forma_pago": forma.id, "valor_pago": "1000"}]},
            )
            on_commit_flush()

        assert out["data"]["contabilidad"]["pagar"]["encolado"] is True
        assert out["data"]["contabilidad"]["cerrar"]["encolado"] is False
        mock_publish.assert_called_once()
        _, envelope = mock_publish.call_args[0]
        assert envelope.payload["momento"] == MOMENTO_PAGAR

    def test_pagar_cierra_edicion_encola_en_primer_momento(
        self, empresa_contabilidad, on_commit_flush
    ):
        user = _user_con_permisos()
        _grant(user, "inventory", "documentopago", "delete_documentopago")
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        forma = FormaDePagoFactory(activo=True)
        FormaDePagoPlazoFactory(
            forma_de_pago=forma, plazo=0, porcentaje_valor=100, porcentaje_iva=0
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
            modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
            modo_interfaz_cxc=ModoInterfazCxcChoices.SIN_INTERFAZ,
            modo_interfaz_cxp=ModoInterfazCxpChoices.SIN_INTERFAZ,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            fecha=date(2026, 6, 10),
            tercero=TerceroFactory(activo=True),
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            tot_gran_total=Decimal("1000"),
            anulado=False,
        )
        _add_item(doc)

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            out = DocumentoService.pagar_documento(
                user,
                doc.id,
                {"pagos": [{"forma_pago": forma.id, "valor_pago": "1000"}]},
            )
            on_commit_flush()

        assert out["data"]["contabilidad"]["pagar"]["encolado"] is True
        assert out["data"]["contabilidad"]["cerrar"]["encolado"] is False
        mock_publish.assert_called_once()
        _, envelope = mock_publish.call_args[0]
        assert envelope.payload["momento"] == MOMENTO_PAGAR
