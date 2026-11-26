from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices, EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    NaturalezaChoices,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.services.informe_facturas_no_pagadas_anuladas_service import (
    InformeFacturasNoPagadasAnuladasParams,
    InformeFacturasNoPagadasAnuladasService,
)
from ewoa.users.tests.factories import UserFactory


def _user():
    u = UserFactory()
    u.is_superuser = True
    u.save()
    return u


@pytest.mark.django_db
@pytest.mark.unit
def test_informe_facturas_no_pagadas_anuladas_filtra_y_totales():
    user = _user()
    bodega = BodegaFactory()
    otra_bodega = BodegaFactory()
    producto = ProductoFactory()

    tipo_fv_multipago = TipoDocumentoFactory(
        codigo="FVE",
        naturaleza=NaturalezaChoices.SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
    )
    tipo_fv_unico = TipoDocumentoFactory(
        codigo="FVP",
        naturaleza=NaturalezaChoices.SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
    )

    doc_no_pagada = DocumentoFactory(
        tipo_de_documento=tipo_fv_multipago,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=12345,
        anulado=False,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    doc_anulada = DocumentoFactory(
        tipo_de_documento=tipo_fv_unico,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=12346,
        anulado=True,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    doc_no_incluye = DocumentoFactory(
        tipo_de_documento=tipo_fv_multipago,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=12347,
        anulado=False,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    doc_en_edicion = DocumentoFactory(
        tipo_de_documento=tipo_fv_multipago,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=12351,
        anulado=False,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
    )

    for doc, bod in (
        (doc_no_pagada, bodega),
        (doc_anulada, bodega),
        (doc_no_incluye, bodega),
        (doc_en_edicion, bodega),
    ):
        DocumentoItemFactory(
            documento=doc,
            producto=producto,
            bodega=bod,
            bodega_destino=bod,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )

    doc_otra_bodega = DocumentoFactory(
        tipo_de_documento=tipo_fv_multipago,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=12348,
        anulado=False,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    DocumentoItemFactory(
        documento=doc_otra_bodega,
        producto=producto,
        bodega=otra_bodega,
        bodega_destino=otra_bodega,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("100"),
        tot_gran_total=Decimal("100"),
    )

    # FV pago único + estado_pago 0: no entra (solo "no pagada" con pago múltiple).
    doc_sin_pagar_pago_unico = DocumentoFactory(
        tipo_de_documento=tipo_fv_unico,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=12349,
        anulado=False,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    DocumentoItemFactory(
        documento=doc_sin_pagar_pago_unico,
        producto=producto,
        bodega=bodega,
        bodega_destino=bodega,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("100"),
        tot_gran_total=Decimal("100"),
    )

    # Anulada + sin pagar + multipago: una sola fila, etiqueta Anulada.
    doc_anulada_multipago_sin_pagar = DocumentoFactory(
        tipo_de_documento=tipo_fv_multipago,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=12350,
        anulado=True,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    DocumentoItemFactory(
        documento=doc_anulada_multipago_sin_pagar,
        producto=producto,
        bodega=bodega,
        bodega_destino=bodega,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("100"),
        tot_gran_total=Decimal("100"),
    )

    out = InformeFacturasNoPagadasAnuladasService.generar(
        user,
        InformeFacturasNoPagadasAnuladasParams(
            fecha=date(2026, 4, 1),
            bodega_id=bodega.pk,
        ),
    )

    # Regla actual: no filtra por estado_edicion, por eso incluye también 01-12351.
    assert out["data"]["totales"]["total_no_pagadas"] == 2
    assert out["data"]["totales"]["total_anuladas"] == 2
    assert out["data"]["totales"]["total_registros"] == 4
    estados = {x["numero_documento"]: x["estado"] for x in out["data"]["facturas"]}
    assert estados["01-12345"] == "No pagada"
    assert estados["01-12351"] == "No pagada"
    assert estados["01-12346"] == "Anulada"
    assert estados["01-12350"] == "Anulada"
    assert "01-12347" not in estados
    assert "01-12348" not in estados
    assert "01-12349" not in estados
    fila_no_pagada = next(
        x for x in out["data"]["facturas"] if x["numero_documento"] == "01-12345"
    )
    assert fila_no_pagada["estado_pago"] == 0
    assert fila_no_pagada["anulado"] is False
