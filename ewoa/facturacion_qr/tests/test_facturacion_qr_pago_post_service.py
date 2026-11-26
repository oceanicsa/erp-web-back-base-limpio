"""
Pago aprobado tienda virtual — registrar_pago_tienda_virtual_aprobado.
"""

from decimal import Decimal
from unittest.mock import patch

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.facturacion_qr.services.facturacion_qr_config_service import (
    FacturacionQrConfigService,
)
from ewoa.facturacion_qr.services.facturacion_qr_pago_post_service import (
    registrar_pago_tienda_virtual_aprobado,
)
from ewoa.inventory.models.documentos import OrigenChoices
from ewoa.inventory.tests.factories import DocumentoFactory, FormaDePagoFactory
from ewoa.pos_qr.models.qr_pago_wompi import QrPagoWompi, QrPagoWompiEstadoChoices
from ewoa.pos_qr.services.qr_pago_wompi_service import QrPagoWompiService

RUTA_REGISTRAR = (
    "ewoa.facturacion_qr.services.facturacion_qr_pago_post_service."
    "registrar_pago_tienda_virtual_aprobado"
)

RUTA_PAGAR = (
    "ewoa.facturacion_qr.services.facturacion_qr_pago_post_service."
    "DocumentoService.pagar_documento"
)
RUTA_NOTIFY = (
    "ewoa.facturacion_qr.services.facturacion_qr_pago_post_service."
    "enviar_notificacion_empresa"
)
RUTA_EMPRESA = (
    "ewoa.facturacion_qr.services.facturacion_qr_pago_post_service.get_current_empresa"
)


@pytest.mark.django_db
def test_registrar_pago_tienda_marca_origen_y_notifica(user):
    empresa = SuscriptorEmpresaFactory()
    user.empresa_id = empresa.id
    user.is_superuser = True
    user.save(update_fields=["empresa_id", "is_superuser"])
    forma = FormaDePagoFactory(activo=True, para_ventas=True)
    config = FacturacionQrConfigService.get_or_create_config()
    config.forma_pago = forma
    config.save(update_fields=["forma_pago"])

    # pylint: disable=protected-access
    documento = DocumentoFactory(
        mesa=None,
        facturacion_qr_public_token="tok-post-1",
        origen=OrigenChoices.TIENDA_VIRTUAL,
        tot_gran_total=Decimal("25000"),
        qr_awaiting_payment=True,
        qr_pagado=False,
    )
    pago = QrPagoWompi.objects.create(
        token="tok-post-1",
        mesa_id=0,
        documento=documento,
        referencia="FQR-post-1",
        estado=QrPagoWompiEstadoChoices.APROBADO,
        amount_in_cents=2500000,
    )

    with (
        patch(RUTA_PAGAR) as mock_pagar,
        patch(RUTA_NOTIFY) as mock_notify,
        patch(RUTA_EMPRESA, return_value=empresa),
        patch(
            "ewoa.facturacion_qr.services.facturacion_qr_pago_post_service."
            "get_qr_service_user",
            return_value=user,
        ),
    ):
        registrar_pago_tienda_virtual_aprobado(documento, pago)

    mock_pagar.assert_called_once()
    mock_notify.assert_called_once()
    assert mock_notify.call_args.kwargs.get("evento") == "venta_virtual"
    assert mock_notify.call_args.kwargs.get("documento_id") == documento.id
    documento.refresh_from_db()
    assert documento.origen == OrigenChoices.TIENDA_VIRTUAL
    assert documento.qr_pagado is True
    assert documento.qr_awaiting_payment is False


@pytest.mark.django_db
def test_pago_aprobado_tienda_virtual_sin_mesa_no_falla_y_registra():
    documento = DocumentoFactory(
        mesa=None,
        facturacion_qr_public_token="tok-post-2",
        origen=OrigenChoices.TIENDA_VIRTUAL,
        tot_gran_total=Decimal("10000"),
        qr_awaiting_payment=True,
        qr_pagado=False,
    )
    pago = QrPagoWompi.objects.create(
        token="tok-post-2",
        mesa_id=0,
        documento=documento,
        referencia="FQR-post-2",
        estado=QrPagoWompiEstadoChoices.APROBADO,
        amount_in_cents=1000000,
    )

    with patch.object(
        QrPagoWompiService,
        "_registrar_pago_caja_forma_qr",
    ) as mock_registrar:
        # pylint: disable=protected-access
        QrPagoWompiService._marcar_documento_pagado_y_notificar(pago)

    mock_registrar.assert_called_once()
    assert mock_registrar.call_args[0][0].id == documento.id
