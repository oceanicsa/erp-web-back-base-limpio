"""Tests — guards clasificación correo."""

import pytest

from ewoa.inventory.errors.errores_documento import (
    DocumentoCorreoClasificacionPendienteError,
    DocumentoCorreoRevisionPendienteError,
)
from ewoa.inventory.models.documentos import (
    ClasificacionCompraEstadoChoices,
    OrigenChoices,
)
from ewoa.inventory.services.correo_factura_compra.guards import (
    requiere_clasificacion_correo,
    validar_clasificacion_correo_confirmada,
    validar_factura_correo_para_cierre_contable,
    validar_revision_correo_completada,
)
from ewoa.inventory.tests.factories import DocumentoFactory


@pytest.mark.django_db
def test_requiere_clasificacion_solo_correo_sin_confirmar():
    documento = DocumentoFactory(
        origen=OrigenChoices.EMAIL,
        clasificacion_compra_estado=ClasificacionCompraEstadoChoices.SIN_CLASIFICAR,
    )
    assert requiere_clasificacion_correo(documento) is True


@pytest.mark.django_db
def test_no_requiere_clasificacion_si_confirmada():
    documento = DocumentoFactory(
        origen=OrigenChoices.EMAIL,
        clasificacion_compra_estado=ClasificacionCompraEstadoChoices.CONFIRMADA,
    )
    assert requiere_clasificacion_correo(documento) is False


@pytest.mark.django_db
def test_validar_lanza_si_pendiente():
    documento = DocumentoFactory(
        origen=OrigenChoices.EMAIL,
        clasificacion_compra_estado=ClasificacionCompraEstadoChoices.PROPUESTA,
    )
    with pytest.raises(DocumentoCorreoClasificacionPendienteError):
        validar_clasificacion_correo_confirmada(documento)


@pytest.mark.django_db
def test_validar_revision_lanza_si_pendiente():
    documento = DocumentoFactory(
        origen=OrigenChoices.EMAIL,
        clasificacion_compra_estado=ClasificacionCompraEstadoChoices.CONFIRMADA,
        requiere_revision_correo=True,
    )
    with pytest.raises(DocumentoCorreoRevisionPendienteError):
        validar_revision_correo_completada(documento)


@pytest.mark.django_db
def test_validar_cierre_contable_exige_revision():
    documento = DocumentoFactory(
        origen=OrigenChoices.EMAIL,
        clasificacion_compra_estado=ClasificacionCompraEstadoChoices.CONFIRMADA,
        requiere_revision_correo=True,
    )
    with pytest.raises(DocumentoCorreoRevisionPendienteError):
        validar_factura_correo_para_cierre_contable(documento)
