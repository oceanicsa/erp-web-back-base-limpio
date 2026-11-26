"""Sincronización tipo documento contabilidad ↔ tipo documento inventario."""

from unittest.mock import patch

import pytest

from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.tipo_comprobante_service import TipoComprobanteService
from ewoa.contabilidad.tests.factories import DocumentoCtFactory
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService
from ewoa.inventory.tests.factories import TipoDocumentoFactory


@pytest.fixture(autouse=True)
def _empresa_con_modulo_contabilidad():
    with patch(
        "ewoa.contabilidad.services.tipo_comprobante_service."
        "empresa_tiene_modulo_contabilidad_para_usuario",
        return_value=True,
    ):
        yield


@pytest.mark.django_db
def test_crear_desde_tipo_documento_crea_comprobante_clase_150():
    tipo_documento = TipoDocumentoFactory(
        codigo="ENT01",
        descripcion="Entrada por compra",
    )
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=None,
        tipo_documento=tipo_documento,
    )
    assert comprobante.codigo == "ENT01"
    assert comprobante.descripcion == "Entrada por compra"
    assert (
        comprobante.clase_documento
        == ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS
    )
    assert comprobante.tipo_de_documento_id == tipo_documento.pk
    assert comprobante.activo is True


@pytest.mark.django_db
def test_crear_desde_tipo_documento_descripcion_250_caracteres():
    descripcion = "A" * 250
    tipo_documento = TipoDocumentoFactory(codigo="MAX250", descripcion=descripcion)
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=None,
        tipo_documento=tipo_documento,
    )
    assert comprobante is not None
    assert len(comprobante.descripcion) == 250
    assert comprobante.descripcion == descripcion
    assert comprobante.codigo == "MAX250"
    assert comprobante.tipo_de_documento_id == tipo_documento.pk


@pytest.mark.django_db
def test_crear_desde_tipo_documento_idempotente():
    tipo_documento = TipoDocumentoFactory(codigo="SAL01", descripcion="Salida venta")
    primero = TipoComprobanteService.crear_desde_tipo_documento(
        user=None,
        tipo_documento=tipo_documento,
    )
    segundo = TipoComprobanteService.crear_desde_tipo_documento(
        user=None,
        tipo_documento=tipo_documento,
    )
    assert primero.pk == segundo.pk
    assert TipoComprobante.objects.filter(tipo_de_documento=tipo_documento).count() == 1


@pytest.mark.django_db
def test_crear_desde_tipo_documento_conflicto_agrega_sufijo_numerico():
    TipoComprobante.objects.create(
        codigo="HOLA",
        descripcion="hola",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
        activo=True,
    )
    tipo_documento = TipoDocumentoFactory(codigo="HOLA", descripcion="hola")
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=None,
        tipo_documento=tipo_documento,
    )
    assert comprobante.codigo == "HOLA-2"
    assert comprobante.descripcion == "hola-2"
    assert comprobante.tipo_de_documento_id == tipo_documento.pk


@pytest.mark.django_db
def test_crear_desde_tipo_documento_descripcion_duplicada_agrega_sufijo():
    TipoComprobante.objects.create(
        codigo="OTRO",
        descripcion="Misma descripción",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
        activo=True,
    )
    tipo_documento = TipoDocumentoFactory(
        codigo="DOC02",
        descripcion="Misma descripción",
    )
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=None,
        tipo_documento=tipo_documento,
    )
    assert comprobante.codigo == "DOC02-2"
    assert comprobante.descripcion == "Misma descripción-2"


@pytest.mark.django_db
def test_sincronizar_actualiza_codigo_descripcion_y_activo():
    tipo_documento = TipoDocumentoFactory(
        codigo="INV01",
        descripcion="Inventario base",
        activo=True,
    )
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=None,
        tipo_documento=tipo_documento,
    )
    tipo_documento.codigo = "INV02"
    tipo_documento.descripcion = "Inventario modificado"
    tipo_documento.activo = False
    tipo_documento.save()

    sincronizado = TipoComprobanteService.sincronizar_desde_tipo_documento(
        tipo_documento
    )
    comprobante.refresh_from_db()
    assert sincronizado.pk == comprobante.pk
    assert comprobante.codigo == "INV02"
    assert comprobante.descripcion == "Inventario modificado"
    assert comprobante.activo is False


@pytest.mark.django_db
def test_eliminar_tipo_documento_elimina_comprobante_sin_documentos_ct(admin):
    tipo_documento = TipoDocumentoFactory(codigo="DEL01", descripcion="A eliminar")
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=admin,
        tipo_documento=tipo_documento,
    )
    pk_comprobante = comprobante.pk

    TipoDocumentoService.delete_tipo_documento(admin, tipo_documento.pk)

    assert not TipoDocumento.objects.filter(pk=tipo_documento.pk).exists()
    assert not TipoComprobante.objects.filter(pk=pk_comprobante).exists()


@pytest.mark.django_db
def test_eliminar_tipo_documento_desvincula_comprobante_con_documentos_ct(admin):
    tipo_documento = TipoDocumentoFactory(codigo="DEL02", descripcion="Con docs CT")
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=admin,
        tipo_documento=tipo_documento,
    )
    DocumentoCtFactory(tipo_comprobante=comprobante)
    pk_comprobante = comprobante.pk

    TipoDocumentoService.delete_tipo_documento(admin, tipo_documento.pk)

    assert not TipoDocumento.objects.filter(pk=tipo_documento.pk).exists()
    comprobante.refresh_from_db()
    assert comprobante.pk == pk_comprobante
    assert comprobante.tipo_de_documento_id is None


@pytest.mark.django_db
def test_eliminar_tipo_comprobante_rechaza_si_tiene_documentos_ct(admin):
    from ewoa.contabilidad.errors import TipoComprobanteEnUsoError

    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=admin,
        tipo_documento=TipoDocumentoFactory(codigo="USO01", descripcion="En uso CT"),
    )
    DocumentoCtFactory(tipo_comprobante=comprobante)

    with pytest.raises(TipoComprobanteEnUsoError):
        TipoComprobanteService.eliminar(user=admin, tipo=comprobante)

    assert TipoComprobante.objects.filter(pk=comprobante.pk).exists()


@pytest.mark.django_db
def test_eliminar_tipo_comprobante_ok_sin_documentos_ct(admin):
    comprobante = TipoComprobanteService.crear_desde_tipo_documento(
        user=admin,
        tipo_documento=TipoDocumentoFactory(codigo="LIB01", descripcion="Libre"),
    )
    pk = comprobante.pk

    TipoComprobanteService.eliminar(user=admin, tipo=comprobante)

    assert not TipoComprobante.objects.filter(pk=pk).exists()
