"""Pruebas HU-CTB-002 F5 — publicador contabilidad desde CxP."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import ORIGEN_CXP
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja
from ewoa.cxp.models import (
    DocumentoCxp,
    EgresoCuentaBancaria,
    EgresoObligacionPagada,
    EgresoPago,
)
from ewoa.cxp.models.egreso_pago import EstadoInterfazContabilidadChoices
from ewoa.cxp.services.egreso_interfaz_contabilidad_service import (
    EgresoInterfazContabilidadService,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import BodegaFactory, DocumentoFactory, TipoDocumentoFactory
from ewoa.users.tests.factories import UserFactory

PATCH_MODULO = (
    "ewoa.cxp.services.egreso_interfaz_contabilidad_service."
    "empresa_tiene_modulo_contabilidad"
)
PATCH_EMPRESA = (
    "ewoa.cxp.services.egreso_interfaz_contabilidad_service." "_resolver_empresa_id"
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


def _grant(user, codename: str) -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxp",
        content_type__model="egresopago",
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
def tipo_comprobante_cxp():
    return TipoComprobanteFactory(activo=True, cxp_comprobante_de_egreso=True)


def _egreso_con_obligacion() -> EgresoPago:
    user = UserFactory()
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 6, 10),
        prefijo="FC",
        numero_documento=1,
        anulado=False,
    )
    DocumentoCxp.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 6, 30),
        valor_obligacion=Decimal("500"),
        saldo=Decimal("500"),
    )
    egreso = EgresoPago.objects.create(
        bodega=bodega,
        tipo_documento_egreso=1,
        numero_egreso=1,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        descripcion="Pago CxP",
        usuario=user,
    )
    banco = BancoCaja.objects.create(descripcion="Banco", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="001",
        activo=True,
    )
    EgresoCuentaBancaria.objects.create(
        egreso_pago=egreso,
        cuenta_bancaria_caja=cuenta,
        valor_pagado=Decimal("500"),
    )
    EgresoObligacionPagada.objects.create(
        egreso_pago=egreso,
        documento=documento,
        valor_pagado=Decimal("500"),
    )
    return egreso


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestEgresoInterfazContabilidadService:
    def test_encola_egreso_marca_en_proceso(
        self, empresa_contabilidad, tipo_comprobante_cxp, on_commit_flush
    ):
        egreso = _egreso_con_obligacion()

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = EgresoInterfazContabilidadService.encolar_si_aplica(None, egreso)
            on_commit_flush()

        egreso.refresh_from_db()
        assert result["encolado"] is True
        assert (
            egreso.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.EN_PROCESO
        )
        mock_publish.assert_called_once()
        evento = EventoCola.objects.get(pk=result["evento_cola_id"])
        assert evento.dominio == DOMINIO_CONTABILIDAD
        assert evento.origen == ORIGEN_CXP

    def test_no_encola_sin_modulo_contabilidad(self, tipo_comprobante_cxp):
        egreso = _egreso_con_obligacion()

        with (
            patch(PATCH_EMPRESA, return_value=7),
            patch(PATCH_MODULO, return_value=False),
            patch(PATCH_PUBLISH) as mock_publish,
        ):
            result = EgresoInterfazContabilidadService.encolar_si_aplica(None, egreso)

        assert result["motivo"] == "sin_modulo_contabilidad"
        mock_publish.assert_not_called()

    def test_no_encola_egreso_con_obligacion_saldo_inicial_cxp(
        self, empresa_contabilidad, tipo_comprobante_cxp
    ):
        user = UserFactory()
        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_sicxp = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXP,
            activo=True,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_sicxp,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="01",
            numero_documento=88,
            anulado=False,
        )
        DocumentoCxp.objects.create(
            documento=documento,
            forma_de_pago=documento.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_obligacion=Decimal("500"),
            saldo=Decimal("500"),
        )
        egreso = EgresoPago.objects.create(
            bodega=bodega,
            tipo_documento_egreso=1,
            numero_egreso=88,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            descripcion="SICXP",
            usuario=user,
        )
        EgresoCuentaBancaria.objects.create(
            egreso_pago=egreso,
            forma_pago=documento.forma_de_pago,
            valor_pagado=Decimal("500"),
        )
        EgresoObligacionPagada.objects.create(
            egreso_pago=egreso,
            documento=documento,
            valor_pagado=Decimal("500"),
        )

        with patch(PATCH_PUBLISH) as mock_publish:
            result = EgresoInterfazContabilidadService.encolar_si_aplica(None, egreso)

        assert result["encolado"] is False
        assert result["motivo"] == "saldo_inicial_cxp"
        assert "saldo inicial" in result["mensaje"].lower()
        mock_publish.assert_not_called()

    def test_encola_egreso_mixto_saldo_inicial_y_fcp(
        self, empresa_contabilidad, tipo_comprobante_cxp, on_commit_flush
    ):
        user = UserFactory()
        bodega = BodegaFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        tipo_sicxp = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXP,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXP,
            activo=True,
        )
        doc_sicxp = DocumentoFactory(
            tipo_de_documento=tipo_sicxp,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="01",
            numero_documento=89,
            anulado=False,
        )
        DocumentoCxp.objects.create(
            documento=doc_sicxp,
            forma_de_pago=doc_sicxp.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_obligacion=Decimal("30"),
            saldo=Decimal("30"),
        )
        tipo_fcp = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )
        doc_fcp = DocumentoFactory(
            tipo_de_documento=tipo_fcp,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="FC",
            numero_documento=90,
            anulado=False,
        )
        DocumentoCxp.objects.create(
            documento=doc_fcp,
            forma_de_pago=doc_fcp.forma_de_pago,
            fecha_vencimiento=date(2026, 6, 30),
            valor_obligacion=Decimal("70"),
            saldo=Decimal("70"),
        )
        egreso = EgresoPago.objects.create(
            bodega=bodega,
            tipo_documento_egreso=1,
            numero_egreso=89,
            fecha=date(2026, 6, 15),
            tercero=tercero,
            descripcion="Mixto SICXP+FCP",
            usuario=user,
        )
        EgresoCuentaBancaria.objects.create(
            egreso_pago=egreso,
            forma_pago=doc_fcp.forma_de_pago,
            valor_pagado=Decimal("100"),
        )
        EgresoObligacionPagada.objects.create(
            egreso_pago=egreso,
            documento=doc_sicxp,
            valor_pagado=Decimal("30"),
        )
        EgresoObligacionPagada.objects.create(
            egreso_pago=egreso,
            documento=doc_fcp,
            valor_pagado=Decimal("70"),
        )

        with patch(PATCH_PUBLISH, return_value="1700000000000-0") as mock_publish:
            result = EgresoInterfazContabilidadService.encolar_si_aplica(None, egreso)
            on_commit_flush()

        assert result["encolado"] is True
        mock_publish.assert_called_once()
