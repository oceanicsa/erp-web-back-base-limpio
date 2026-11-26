"""
Pruebas HU-CTB-002 F4 — publicador contabilidad desde CxC.
"""

# pylint: disable=redefined-outer-name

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
    ORIGEN_CXC,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.cxc.models import (
    BancoCaja,
    CuentaBancariaCaja,
    DocumentoCxc,
    ReciboCaja,
    ReciboFacturaPagada,
)
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices
from ewoa.cxc.services.recibo_cxc_service import ReciboCxcService
from ewoa.cxc.services.recibo_interfaz_contabilidad_service import (
    ReciboInterfazContabilidadService,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

PATCH_MODULO = (
    "ewoa.cxc.services.recibo_interfaz_contabilidad_service."
    "empresa_tiene_modulo_contabilidad"
)
PATCH_EMPRESA = (
    "ewoa.cxc.services.recibo_interfaz_contabilidad_service._resolver_empresa_id"
)
PATCH_PUBLISH = "ewoa.core.queue.outbox.EventPublisher.publish"


@pytest.fixture
def on_commit_flush():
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


def _grant(user, codename: str, model: str) -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxc",
        content_type__model=model,
    )
    user.user_permissions.add(perm)


@pytest.fixture
def empresa_contabilidad():
    with (
        patch(PATCH_EMPRESA, return_value=7),
        patch(PATCH_MODULO, return_value=True),
    ):
        yield


@pytest.fixture
def tipo_comprobante_cxc():
    return TipoComprobanteFactory(activo=True, cxc_recibo_de_caja=True)


def _recibo_con_factura(tipo_documento_recibo: str = "recibo") -> ReciboCaja:
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 6, 10),
        prefijo="FV",
        numero_documento=1,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 6, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    recibo = ReciboCaja.objects.create(
        bodega=bodega,
        tipo_documento_recibo=tipo_documento_recibo,
        numero_recibo=1,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        descripcion="Test",
        usuario=user,
    )
    ReciboFacturaPagada.objects.create(
        recibo_caja=recibo,
        documento=documento,
        valor_pagado=Decimal("100"),
    )
    return recibo


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestReciboInterfazContabilidadService:
    def test_encola_recibo_marca_en_proceso(
        self, empresa_contabilidad, tipo_comprobante_cxc, on_commit_flush
    ):
        recibo = _recibo_con_factura("recibo")

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = ReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)
            on_commit_flush()

        recibo.refresh_from_db()
        assert result["aplica"] is True
        assert result["encolado"] is True
        assert result["tipo_documento_recibo"] == "recibo"
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        mock_publish.assert_called_once()
        _, envelope = mock_publish.call_args[0]
        assert envelope.event_type == EVENT_CONTABILIZAR_DOCUMENTO
        assert envelope.tenant_id == 7
        assert envelope.payload == {
            "origen": ORIGEN_CXC,
            "documento_id": recibo.id,
            "tipo_documento_recibo": "recibo",
        }
        assert envelope.correlation_id == f"cxc-recibo-{recibo.id}"

        evento = EventoCola.objects.get(pk=result["evento_cola_id"])
        assert evento.dominio == DOMINIO_CONTABILIDAD
        assert evento.origen == ORIGEN_CXC
        assert evento.referencia_id == recibo.id
        assert evento.estado == EstadoEventoColaChoices.PUBLICADO

    def test_no_encola_sin_modulo_contabilidad(self, tipo_comprobante_cxc):
        recibo = _recibo_con_factura()

        with (
            patch(PATCH_EMPRESA, return_value=7),
            patch(PATCH_MODULO, return_value=False),
            patch(PATCH_PUBLISH) as mock_publish,
        ):
            result = ReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)

        recibo.refresh_from_db()
        assert result["motivo"] == "sin_modulo_contabilidad"
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        mock_publish.assert_not_called()

    def test_encola_nota_debito_marca_en_proceso(
        self, empresa_contabilidad, tipo_comprobante_cxc, on_commit_flush
    ):
        recibo = _recibo_con_factura("nota_debito")

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = ReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)
            on_commit_flush()

        recibo.refresh_from_db()
        assert result["aplica"] is True
        assert result["encolado"] is True
        assert result["tipo_documento_recibo"] == "nota_debito"
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        mock_publish.assert_called_once()
        _, envelope = mock_publish.call_args[0]
        assert envelope.payload["tipo_documento_recibo"] == "nota_debito"
        assert envelope.correlation_id == f"cxc-nota_debito-{recibo.id}"

    def test_no_encola_sin_tipo_comprobante_cxc(self, empresa_contabilidad):
        recibo = _recibo_con_factura()

        with patch(PATCH_PUBLISH) as mock_publish:
            result = ReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)

        assert result["motivo"] == "tipo_no_contabiliza"
        mock_publish.assert_not_called()

    def test_no_encola_recibo_con_factura_saldo_inicial_cxc(
        self, empresa_contabilidad, tipo_comprobante_cxc
    ):
        user = UserFactory()
        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_sicxc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC,
            activo=True,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_sicxc,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="01",
            numero_documento=99,
            anulado=False,
        )
        DocumentoCxc.objects.create(
            documento=documento,
            forma_de_pago=documento.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_factura=Decimal("100"),
            saldo=Decimal("100"),
        )
        recibo = ReciboCaja.objects.create(
            bodega=bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=99,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            descripcion="SICXC",
            usuario=user,
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo,
            documento=documento,
            valor_pagado=Decimal("100"),
        )

        with patch(PATCH_PUBLISH) as mock_publish:
            result = ReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)

        assert result["encolado"] is False
        assert result["motivo"] == "saldo_inicial_cxc"
        assert "saldo inicial" in result["mensaje"].lower()
        mock_publish.assert_not_called()

    def test_serializer_marca_saldo_inicial_cxc(
        self, empresa_contabilidad, tipo_comprobante_cxc
    ):
        from ewoa.cxc.serializers.recibo_cxc import ReciboCajaReadSerializer

        user = UserFactory()
        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_sicxc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC,
            activo=True,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_sicxc,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="01",
            numero_documento=100,
            anulado=False,
        )
        DocumentoCxc.objects.create(
            documento=documento,
            forma_de_pago=documento.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_factura=Decimal("100"),
            saldo=Decimal("100"),
        )
        recibo = ReciboCaja.objects.create(
            bodega=bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=100,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            descripcion="SICXC serializer",
            usuario=user,
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo,
            documento=documento,
            valor_pagado=Decimal("100"),
        )

        data = ReciboCajaReadSerializer(recibo).data
        assert data["incluye_saldo_inicial_cxc"] is True
        assert data["contabilizacion_motor_disponible"] is False

    def test_encola_recibo_mixto_saldo_inicial_y_fep(
        self, empresa_contabilidad, tipo_comprobante_cxc, on_commit_flush
    ):
        from ewoa.cxc.serializers.recibo_cxc import ReciboCajaReadSerializer

        user = UserFactory()
        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_sicxc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC,
            activo=True,
        )
        doc_sicxc = DocumentoFactory(
            tipo_de_documento=tipo_sicxc,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="01",
            numero_documento=101,
            anulado=False,
        )
        DocumentoCxc.objects.create(
            documento=doc_sicxc,
            forma_de_pago=doc_sicxc.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_factura=Decimal("50"),
            saldo=Decimal("50"),
        )
        tipo_fep = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=True,
        )
        doc_fep = DocumentoFactory(
            tipo_de_documento=tipo_fep,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="FV",
            numero_documento=102,
            anulado=False,
        )
        DocumentoCxc.objects.create(
            documento=doc_fep,
            forma_de_pago=doc_fep.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_factura=Decimal("50"),
            saldo=Decimal("50"),
        )
        recibo = ReciboCaja.objects.create(
            bodega=bodega,
            tipo_documento_recibo="recibo",
            numero_recibo=101,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            descripcion="Mixto SICXC+FEP",
            usuario=user,
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo,
            documento=doc_sicxc,
            valor_pagado=Decimal("50"),
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo,
            documento=doc_fep,
            valor_pagado=Decimal("50"),
        )

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = ReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)
            on_commit_flush()

        assert result["encolado"] is True
        mock_publish.assert_called_once()
        data = ReciboCajaReadSerializer(recibo).data
        assert data["incluye_saldo_inicial_cxc"] is True
        assert data["contabilizacion_motor_disponible"] is True

    def test_estado_interfaz_efectivo_tras_ct_anulado(
        self, empresa_contabilidad, tipo_comprobante_cxc
    ):
        from ewoa.contabilidad.tests.factories import DocumentoCtFactory
        from ewoa.cxc.serializers.recibo_cxc import ReciboCajaReadSerializer

        recibo = _recibo_con_factura()
        recibo.estado_interfaz_contabilidad = (
            EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        recibo.save(update_fields=["estado_interfaz_contabilidad"])
        DocumentoCtFactory(
            recibo_origen=recibo,
            anulado=True,
        )

        data = ReciboCajaReadSerializer(recibo).data
        assert data["estado_interfaz_contabilidad"] == int(
            EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )
        recibo.refresh_from_db()
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
        )

    def test_no_reencola_si_ya_en_proceso(
        self, empresa_contabilidad, tipo_comprobante_cxc
    ):
        recibo = _recibo_con_factura()
        recibo.estado_interfaz_contabilidad = (
            EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        recibo.save(update_fields=["estado_interfaz_contabilidad"])

        with patch(PATCH_PUBLISH) as mock_publish:
            result = ReciboInterfazContabilidadService.encolar_si_aplica(None, recibo)

        assert result["motivo"] == "estado_interfaz_no_pendiente"
        mock_publish.assert_not_called()


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestReciboCxcServiceHookContabilidad:
    def test_create_recibo_respuesta_incluye_contabilidad(
        self, empresa_contabilidad, tipo_comprobante_cxc, on_commit_flush
    ):
        user = UserFactory()
        _grant(user, "add_recibocaja", "recibocaja")
        PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        banco = BancoCaja.objects.create(descripcion="Caja", activo=True)
        cuenta = CuentaBancariaCaja.objects.create(
            banco_caja=banco,
            numero_cuenta="001",
            activo=True,
        )
        documento = DocumentoFactory(
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="FV",
            numero_documento=99,
            anulado=False,
        )
        doc_cxc = DocumentoCxc.objects.create(
            documento=documento,
            forma_de_pago=documento.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_factura=Decimal("100"),
            saldo=Decimal("100"),
        )
        payload = {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-06-15",
            "tercero": tercero.id,
            "descripcion": "Pago cartera",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "100"}
            ],
            "facturas_pagadas": [
                {
                    "factura": doc_cxc.id,
                    "valor_pagado": "100",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                    "ajuste_al_peso": "0",
                }
            ],
        }

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            out = ReciboCxcService().create_recibo(user, payload)
            on_commit_flush()

        recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
        assert out["data"]["estado_interfaz_contabilidad"] == int(
            EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        assert out["data"]["contabilidad"]["encolado"] is True
        assert EventoCola.objects.filter(
            dominio=DOMINIO_CONTABILIDAD,
            origen=ORIGEN_CXC,
            referencia_id=recibo.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        ).exists()
        mock_publish.assert_called_once()
