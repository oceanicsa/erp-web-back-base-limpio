"""
Registro electrónico sin payload: NCV no exige motivo_nota_dian.
"""

# pylint: disable=protected-access

import pytest

from ewoa.inventory.constants.documento_constants import DianTiposOperacionConstants
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_electronico import (
    MotivoNotaDianRequiredError,
    TipoOperacionDianNotFoundError,
)
from ewoa.inventory.models.documentos import DocumentoElectronico
from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory

pytestmark = pytest.mark.django_db


def _tipo_operacion_estandar() -> DianTiposOperaciones:
    op, _ = DianTiposOperaciones.objects.get_or_create(
        codigo=DianTiposOperacionConstants.CODIGO_ESTANDAR,
        defaults={
            "descripcion": "Estándar",
            "faclatam_id": 10,
        },
    )
    return op


def _documento_ncv():
    tipo_doc = TipoDocumentoFactory(
        codigo="NCV",
        descripcion="Nota Crédito FV Electrónica",
        activo=True,
        es_documento_electronico=True,
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        tipo_operacion_dian=None,
    )
    return DocumentoFactory(tipo_de_documento=tipo_doc)


def _documento_ndv():
    tipo_doc = TipoDocumentoFactory(
        codigo="NDV",
        descripcion="Nota Débito FV Electrónica",
        activo=True,
        es_documento_electronico=True,
        clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        tipo_operacion_dian=None,
    )
    return DocumentoFactory(tipo_de_documento=tipo_doc)


@pytest.mark.unit
def test_registrar_ncv_sin_info_electronica_no_exige_motivo():
    """
    Sin bloque electrónico: autoasigna tipo op y no pide motivo de nota.
    """
    tipo_op = _tipo_operacion_estandar()
    documento = _documento_ncv()

    DocumentoService._registrar_documento_electronico(documento, None)

    fe = DocumentoElectronico.objects.get(documento=documento)
    assert fe.tipo_de_operacion_dian_id == tipo_op.id
    assert fe.motivo_nota_dian_id is None


@pytest.mark.unit
def test_registrar_ncv_con_info_electronica_vacia_exige_motivo():
    """
    Con bloque electrónico (aunque sin motivo): sí exige motivo_nota_dian.
    """
    _tipo_operacion_estandar()
    documento = _documento_ncv()

    with pytest.raises(MotivoNotaDianRequiredError):
        DocumentoService._registrar_documento_electronico(documento, {})


@pytest.mark.unit
def test_registrar_ndv_con_info_electronica_vacia_no_exige_motivo():
    """
    ND factura venta: motivo_nota_dian es opcional.
    """
    _tipo_operacion_estandar()
    documento = _documento_ndv()

    DocumentoService._registrar_documento_electronico(documento, {})

    fe = DocumentoElectronico.objects.get(documento=documento)
    assert fe.motivo_nota_dian_id is None


@pytest.mark.unit
def test_resolver_tipo_operacion_sin_codigo_10_falla_claro():
    DianTiposOperaciones.objects.filter(
        codigo=DianTiposOperacionConstants.CODIGO_ESTANDAR
    ).delete()
    documento = _documento_ncv()

    with pytest.raises(TipoOperacionDianNotFoundError):
        DocumentoService._resolver_tipo_operacion_dian_id(documento, None)
