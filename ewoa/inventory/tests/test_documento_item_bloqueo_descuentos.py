"""
Bloqueo de descuentos por usuario y tipo de documento.
"""

# pylint: disable=protected-access

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemDescuentoRequeridoError,
    DocumentoItemDescuentoRestringidoError,
)
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_validar_descuentos_rechaza_usuario_prohibido():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        activo=True,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_REQUERIDO,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 4, 10))
    user = UserFactory(prohibir_descuentos_movimientos=True)
    data = {"descuento_porcentaje": Decimal("10"), "descuento_valor": Decimal("0")}

    with pytest.raises(DocumentoItemDescuentoRestringidoError):
        DocumentoItemService._validar_descuentos_usuario_y_tipo(user, doc, data)


@pytest.mark.django_db
def test_validar_descuentos_rechaza_si_tipo_no_permite_porcentaje():
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        activo=True,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.NO,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, fecha=date(2026, 4, 10))
    user = UserFactory(prohibir_descuentos_movimientos=False)
    data = {"descuento_porcentaje": Decimal("5"), "descuento_valor": Decimal("0")}

    with pytest.raises(DocumentoItemDescuentoRestringidoError):
        DocumentoItemService._validar_descuentos_usuario_y_tipo(user, doc, data)


@pytest.mark.django_db
def test_validar_descuentos_exige_porcentaje_si_requerido():
    tipo = TipoDocumentoFactory(
        activo=True,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_REQUERIDO,
    )
    data = {"descuento_porcentaje": Decimal("0"), "descuento_valor": Decimal("0")}

    with pytest.raises(DocumentoItemDescuentoRequeridoError):
        DocumentoItemService._validar_descuentos_tipo_documento(tipo, data)


@pytest.mark.django_db
def test_validar_descuentos_opcional_permite_cero():
    tipo = TipoDocumentoFactory(
        activo=True,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_OPCIONAL,
    )
    data = {"descuento_porcentaje": Decimal("0"), "descuento_valor": Decimal("0")}

    DocumentoItemService._validar_descuentos_tipo_documento(tipo, data)


@pytest.mark.django_db
def test_validar_descuentos_permite_total_valor_cuando_hay_porcentaje_fep():
    tipo = TipoDocumentoFactory(
        activo=True,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        det_req_descuento_dinero=CabReqTipoDocumentoChoices.NO,
    )
    data = {
        "descuento_porcentaje": Decimal("50"),
        "descuento_valor": Decimal("10000"),
    }

    DocumentoItemService._validar_descuentos_tipo_documento(tipo, data)


@pytest.mark.django_db
def test_validar_descuentos_rechaza_solo_valor_si_tipo_no_permite_dinero():
    tipo = TipoDocumentoFactory(
        activo=True,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        det_req_descuento_dinero=CabReqTipoDocumentoChoices.NO,
    )
    data = {"descuento_porcentaje": Decimal("0"), "descuento_valor": Decimal("500")}

    with pytest.raises(DocumentoItemDescuentoRestringidoError):
        DocumentoItemService._validar_descuentos_tipo_documento(tipo, data)
