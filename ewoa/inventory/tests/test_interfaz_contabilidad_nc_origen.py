"""
NC hereda interfaz contable del tipo de la factura origen.
"""

import pytest

from ewoa.contabilidad.tests.factories import DocumentoCtFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.models.tipo_documento import ModoInterfazContabilidadChoices
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.utils.interfaz_contabilidad import (
    documento_requiere_interfaz_contabilidad,
    documento_tiene_asiento_ct_vigente,
    modo_interfaz_contabilidad_efectivo,
    payload_estado_contabilizacion,
)

_MODO_INTERFAZ_CTB = ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_nc_hereda_modo_interfaz_desde_factura_origen():
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        modo_interfaz_contabilidad=_MODO_INTERFAZ_CTB,
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.SIN_INTERFAZ,
    )
    factura = DocumentoFactory(tipo_de_documento=tipo_fv)
    nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        factura_origen=factura,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
    )
    DocumentoItemFactory(documento=nc, numero_item=1)

    assert modo_interfaz_contabilidad_efectivo(nc) == _MODO_INTERFAZ_CTB
    assert documento_requiere_interfaz_contabilidad(nc) is True
    payload = payload_estado_contabilizacion(nc)
    assert payload["estado_contabilizacion"] == "pendiente"
    assert payload["puede_contabilizar"] is True


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_payload_nc_con_ct_anulado_sigue_pendiente():
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        modo_interfaz_contabilidad=_MODO_INTERFAZ_CTB,
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.SIN_INTERFAZ,
    )
    factura = DocumentoFactory(tipo_de_documento=tipo_fv)
    nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        factura_origen=factura,
    )
    DocumentoCtFactory(documento_inv_origen=nc, anulado=True)
    assert documento_tiene_asiento_ct_vigente(nc) is False
    payload = payload_estado_contabilizacion(nc)
    assert payload["estado_contabilizacion"] == "pendiente"
