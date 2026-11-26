"""HU-03: checkout / confirmación pago QR Wompi."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.test import override_settings
from django.utils import timezone

from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.tests.factories import DocumentoFactory
from ewoa.pos.tests.factories import PosSeccionMesaFactory
from ewoa.pos_qr.errors.errores_qr_pago import (
    QrPagoFirmaInvalidaError,
    QrPagoValidationError,
)
from ewoa.pos_qr.models.pasarela_wompi_config import (
    AmbienteWompiChoices,
    PasarelaWompiConfig,
)
from ewoa.pos_qr.models.qr_pago_wompi import QrPagoWompi, QrPagoWompiEstadoChoices
from ewoa.pos_qr.services.qr_pago_wompi_service import QrPagoWompiService

# 32 url-safe base64 bytes (Fernet)
_TEST_FERNET_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.usefixtures("_fernet_key"),
]


@pytest.fixture
def _fernet_key():
    with override_settings(FERNET_KEY=_TEST_FERNET_KEY):
        yield


RUTA_RESOLVER = "ewoa.pos_qr.services.qr_pago_wompi_service.QrTokenResolver.resolve"
RUTA_NOTIFY_ORDER = (
    "ewoa.core.services.notification_service.enviar_qr_new_order_empresa"
)
RUTA_NOTIFY_TABLE = (
    "ewoa.core.services.notification_service.enviar_qr_table_updated_empresa"
)


def _ctx(mesa, empresa_id=1, token="tok-test"):
    return SimpleNamespace(
        empresa_id=empresa_id,
        mesa_id=mesa.id,
        mesa=mesa,
        token=token,
    )


def _config_validada(**kwargs) -> PasarelaWompiConfig:
    cfg = PasarelaWompiConfig(
        ambiente=AmbienteWompiChoices.SANDBOX,
        llave_publica="pub_test_abc",
        validado_en=timezone.now(),
        **kwargs,
    )
    cfg.establecer_llave_privada("prv_test_abc")
    cfg.establecer_llave_eventos("events_test_secret")
    cfg.establecer_integrity_secret("integrity_test_secret")
    cfg.save()
    return cfg


def _firmar_evento(cfg: PasarelaWompiConfig, event: dict) -> dict:
    props = ["transaction.id", "transaction.status", "transaction.amount_in_cents"]
    tx = (event.get("data") or {}).get("transaction") or {}
    partes = [
        str(tx.get("id") or ""),
        str(tx.get("status") or ""),
        str(tx.get("amount_in_cents") or ""),
    ]
    timestamp = event.get("timestamp") or 1_700_000_000
    secret = cfg.obtener_llave_eventos()
    checksum = hashlib.sha256(
        ("".join(partes) + str(timestamp) + secret).encode("utf-8")
    ).hexdigest()
    event = {**event, "timestamp": timestamp}
    event["signature"] = {"properties": props, "checksum": checksum}
    return event


def _evento_tx(pago: QrPagoWompi, cfg: PasarelaWompiConfig, **tx_overrides) -> dict:
    tx = {
        "id": "wompi-tx-1",
        "status": "APPROVED",
        "reference": pago.referencia,
        "amount_in_cents": pago.amount_in_cents,
        "currency": "COP",
        "status_message": "Aprobada",
        **tx_overrides,
    }
    return _firmar_evento(
        cfg,
        {
            "event": "transaction.updated",
            "data": {"transaction": tx},
        },
    )


@pytest.fixture
def mesa_doc():
    mesa = PosSeccionMesaFactory()
    doc = DocumentoFactory(
        mesa=mesa,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
        qr_awaiting_payment=True,
        qr_pagado=False,
        tot_gran_total=Decimal("15000.00"),
    )
    return mesa, doc


def test_iniciar_checkout_devuelve_firma_y_referencia(mesa_doc):
    mesa, doc = mesa_doc
    _config_validada()
    with patch(RUTA_RESOLVER, return_value=_ctx(mesa)):
        result = QrPagoWompiService.iniciar_checkout("tok-test", doc.id)

    data = result["data"]
    assert data["documento_id"] == doc.id
    assert data["amount_in_cents"] == 1_500_000
    assert data["public_key"].startswith("pub_test_")
    assert data["integrity"]
    assert data["referencia"].startswith("QR")
    assert QrPagoWompi.objects.filter(referencia=data["referencia"]).exists()


def test_iniciar_checkout_nueva_referencia_en_reintento(mesa_doc):
    mesa, doc = mesa_doc
    _config_validada()
    with patch(RUTA_RESOLVER, return_value=_ctx(mesa)):
        r1 = QrPagoWompiService.iniciar_checkout("tok-test", doc.id)
        r2 = QrPagoWompiService.iniciar_checkout("tok-test", doc.id)
    assert r1["data"]["referencia"] != r2["data"]["referencia"]
    assert (
        QrPagoWompi.objects.filter(
            documento=doc, estado=QrPagoWompiEstadoChoices.PENDIENTE
        ).count()
        == 1
    )
    assert (
        QrPagoWompi.objects.filter(
            documento=doc, estado=QrPagoWompiEstadoChoices.CANCELADO
        ).count()
        == 1
    )


def test_iniciar_checkout_exige_integrity_secret(mesa_doc):
    mesa, doc = mesa_doc
    cfg = _config_validada()
    cfg.establecer_integrity_secret("")
    cfg.save()
    with patch(RUTA_RESOLVER, return_value=_ctx(mesa)):
        from ewoa.pos_qr.errors.errores_qr_pago import QrPagoConfigError

        with pytest.raises(QrPagoConfigError):
            QrPagoWompiService.iniciar_checkout("tok-test", doc.id)


def test_webhook_aprobado_marca_qr_pagado_y_notifica(mesa_doc):
    mesa, doc = mesa_doc
    cfg = _config_validada()
    pago = QrPagoWompi.objects.create(
        referencia="QR1-99-abc123def456",
        documento=doc,
        mesa_id=mesa.id,
        token="tok-test",
        amount_in_cents=1_500_000,
        estado=QrPagoWompiEstadoChoices.PENDIENTE,
    )
    event = _evento_tx(pago, cfg)

    empresa = MagicMock(id=7)
    with (
        patch(
            "ewoa.pos_qr.services.qr_pago_wompi_service."
            "QrPagoWompiService._registrar_pago_caja_forma_qr"
        ),
        patch(RUTA_NOTIFY_ORDER) as mock_order,
        patch(RUTA_NOTIFY_TABLE) as mock_table,
        patch(
            "ewoa.core.middleware.get_current_empresa",
            return_value=empresa,
        ),
    ):
        out = QrPagoWompiService.procesar_webhook(cfg, event)

    assert out["matched"] is True
    pago.refresh_from_db()
    doc.refresh_from_db()
    assert pago.estado == QrPagoWompiEstadoChoices.APROBADO
    assert doc.qr_pagado is True
    assert doc.qr_awaiting_payment is False
    assert doc.qr_pending_review is True
    mock_order.assert_called_once()
    mock_table.assert_called_once()
    assert mock_order.call_args.kwargs.get("qr_pagado") is True
    assert mock_table.call_args.kwargs.get("qr_pagado") is True


def test_webhook_aprobado_con_propina_acepta_monto_total(mesa_doc):
    mesa, doc = mesa_doc
    cfg = _config_validada()
    propina = Decimal("2000.00")
    amount = QrPagoWompiService._amount_in_cents(doc, propina=propina)
    pago = QrPagoWompi.objects.create(
        referencia="QR1-99-propina001",
        documento=doc,
        mesa_id=mesa.id,
        token="tok-test",
        amount_in_cents=amount,
        propina=propina,
        estado=QrPagoWompiEstadoChoices.PENDIENTE,
    )
    event = _evento_tx(pago, cfg)

    with (
        patch(
            "ewoa.pos_qr.services.qr_pago_wompi_service."
            "QrPagoWompiService._registrar_pago_caja_forma_qr"
        ),
        patch(RUTA_NOTIFY_ORDER),
        patch(RUTA_NOTIFY_TABLE),
        patch(
            "ewoa.core.middleware.get_current_empresa",
            return_value=MagicMock(id=7),
        ),
    ):
        out = QrPagoWompiService.procesar_webhook(cfg, event)

    assert out["matched"] is True
    pago.refresh_from_db()
    assert pago.estado == QrPagoWompiEstadoChoices.APROBADO


def test_webhook_sin_firma_rechaza(mesa_doc):
    mesa, doc = mesa_doc
    cfg = _config_validada()
    pago = QrPagoWompi.objects.create(
        referencia="QR1-99-nofirma001",
        documento=doc,
        mesa_id=mesa.id,
        token="tok-test",
        amount_in_cents=1_500_000,
        estado=QrPagoWompiEstadoChoices.PENDIENTE,
    )
    event = {
        "event": "transaction.updated",
        "data": {
            "transaction": {
                "id": "tx",
                "status": "APPROVED",
                "reference": pago.referencia,
                "amount_in_cents": pago.amount_in_cents,
            }
        },
    }
    with pytest.raises(QrPagoFirmaInvalidaError):
        QrPagoWompiService.procesar_webhook(cfg, event)


def test_webhook_monto_distinto_rechaza(mesa_doc):
    mesa, doc = mesa_doc
    cfg = _config_validada()
    pago = QrPagoWompi.objects.create(
        referencia="QR1-99-monto001",
        documento=doc,
        mesa_id=mesa.id,
        token="tok-test",
        amount_in_cents=1_500_000,
        estado=QrPagoWompiEstadoChoices.PENDIENTE,
    )
    event = _evento_tx(pago, cfg, amount_in_cents=100_000)
    with pytest.raises(QrPagoValidationError):
        QrPagoWompiService.procesar_webhook(cfg, event)
    pago.refresh_from_db()
    assert pago.estado == QrPagoWompiEstadoChoices.PENDIENTE


def test_assert_tx_reference_ajena(mesa_doc):
    mesa, doc = mesa_doc
    pago = QrPagoWompi.objects.create(
        referencia="QR1-99-refpropia",
        documento=doc,
        mesa_id=mesa.id,
        token="tok-test",
        amount_in_cents=1_500_000,
        estado=QrPagoWompiEstadoChoices.PENDIENTE,
    )
    with pytest.raises(QrPagoValidationError):
        QrPagoWompiService._assert_tx_coincide_pago(
            pago,
            {
                "reference": "OTRA-REF",
                "amount_in_cents": 1_500_000,
                "currency": "COP",
            },
        )


def test_webhook_rechazado_deja_pendiente_de_pago(mesa_doc):
    mesa, doc = mesa_doc
    cfg = _config_validada()
    pago = QrPagoWompi.objects.create(
        referencia="QR1-99-rechazado001",
        documento=doc,
        mesa_id=mesa.id,
        token="tok-test",
        amount_in_cents=1_500_000,
        estado=QrPagoWompiEstadoChoices.PENDIENTE,
    )
    event = _evento_tx(
        pago,
        cfg,
        id="wompi-tx-2",
        status="DECLINED",
        status_message="Fondos insuficientes",
    )
    QrPagoWompiService.procesar_webhook(cfg, event)
    pago.refresh_from_db()
    doc.refresh_from_db()
    assert pago.estado == QrPagoWompiEstadoChoices.RECHAZADO
    assert doc.qr_awaiting_payment is True
    assert doc.qr_pagado is False


def test_consultar_estado_incluye_plan_b_tras_fallos(mesa_doc):
    mesa, doc = mesa_doc
    for i, estado in enumerate(
        [
            QrPagoWompiEstadoChoices.RECHAZADO,
            QrPagoWompiEstadoChoices.ERROR,
            QrPagoWompiEstadoChoices.CANCELADO,
        ]
    ):
        QrPagoWompi.objects.create(
            referencia=f"QR1-99-fail{i:02d}",
            documento=doc,
            mesa_id=mesa.id,
            token="tok-test",
            amount_in_cents=1_500_000,
            estado=estado,
        )
    empresa = MagicMock(id=7)
    with (
        patch(RUTA_RESOLVER, return_value=_ctx(mesa)),
        patch(RUTA_NOTIFY_ORDER) as mock_order,
        patch(RUTA_NOTIFY_TABLE) as mock_table,
        patch(
            "ewoa.core.middleware.get_current_empresa",
            return_value=empresa,
        ),
    ):
        result = QrPagoWompiService.consultar_estado("tok-test", documento_id=doc.id)

    data = result["data"]
    assert data["intentos_fallidos"] == 3
    assert data["plan_b_caja"] is True
    assert data["pending_review"] is True
    assert data["awaiting_payment"] is False
    assert data["pagado"] is False

    doc.refresh_from_db()
    assert doc.qr_pending_review is True
    assert doc.qr_awaiting_payment is False
    assert doc.qr_pagado is False
    mock_order.assert_called_once()
    mock_table.assert_called_once()
    assert mock_order.call_args.kwargs.get("qr_pagado") is False

    # Segunda consulta: idempotente, no re-notifica.
    with (
        patch(RUTA_RESOLVER, return_value=_ctx(mesa)),
        patch(RUTA_NOTIFY_ORDER) as mock_order2,
        patch(RUTA_NOTIFY_TABLE) as mock_table2,
        patch(
            "ewoa.core.middleware.get_current_empresa",
            return_value=empresa,
        ),
    ):
        QrPagoWompiService.consultar_estado("tok-test", documento_id=doc.id)
    mock_order2.assert_not_called()
    mock_table2.assert_not_called()


def test_consultar_recibo_exige_pago_aprobado(mesa_doc):
    mesa, doc = mesa_doc
    with patch(RUTA_RESOLVER, return_value=_ctx(mesa)):
        with pytest.raises(QrPagoValidationError):
            QrPagoWompiService.consultar_recibo("tok-test", doc.id)


def test_consultar_recibo_devuelve_items(mesa_doc):
    mesa, doc = mesa_doc
    doc.qr_pagado = True
    doc.qr_awaiting_payment = False
    doc.save(update_fields=["qr_pagado", "qr_awaiting_payment"])
    QrPagoWompi.objects.create(
        referencia="QR1-99-recibo001",
        documento=doc,
        mesa_id=mesa.id,
        token="tok-test",
        amount_in_cents=1_500_000,
        estado=QrPagoWompiEstadoChoices.APROBADO,
        wompi_transaction_id="tx-recibo-1",
        aprobado_en=timezone.now(),
    )
    with patch(RUTA_RESOLVER, return_value=_ctx(mesa)):
        result = QrPagoWompiService.consultar_recibo("tok-test", doc.id)

    data = result["data"]
    assert data["documento_id"] == doc.id
    assert data["referencia"] == "QR1-99-recibo001"
    assert data["wompi_transaction_id"] == "tx-recibo-1"
    assert isinstance(data["items"], list)


def test_pago_de_otra_mesa_falla(mesa_doc):
    mesa, doc = mesa_doc
    otra = PosSeccionMesaFactory()
    _config_validada()
    with patch(RUTA_RESOLVER, return_value=_ctx(otra)):
        with pytest.raises(QrPagoValidationError):
            QrPagoWompiService.iniciar_checkout("tok-test", doc.id)


def test_firma_integridad_estable():
    firma = QrPagoWompiService._firma_integridad(
        referencia="REF1",
        amount_in_cents=10000,
        currency="COP",
        secret="sec",
    )
    assert len(firma) == 64
    assert firma == QrPagoWompiService._firma_integridad(
        referencia="REF1",
        amount_in_cents=10000,
        currency="COP",
        secret="sec",
    )


def test_esta_validada_exige_integrity():
    cfg = _config_validada()
    assert cfg.esta_validada is True
    cfg.establecer_integrity_secret("")
    cfg.save()
    cfg.refresh_from_db()
    assert cfg.esta_validada is False
