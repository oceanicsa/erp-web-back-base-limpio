"""
Tests unitarios — SeparadoDocumentoService (estados, abonos, destinos).
"""

from decimal import Decimal

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_separado import SeparadoEstadoInvalidoError
from ewoa.inventory.models.documentos import EstadoPagoChoices, EstadoSeparadoChoices
from ewoa.inventory.models.separado import (
    DocumentoSeparadoAbono,
    TipoDocumentoGeneracionDestino,
)
from ewoa.inventory.services.separado_documento_service import SeparadoDocumentoService
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.tests.separado_test_utils import tipo_separado
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_es_documento_separado_por_clase():
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo)
    assert SeparadoDocumentoService.es_documento_separado(doc) is True

    otro = DocumentoFactory(
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_COTIZACION_VENTA
        )
    )
    assert SeparadoDocumentoService.es_documento_separado(otro) is False


def test_total_abonado_ignora_anulados():
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo, tot_gran_total=Decimal("10000"))
    fp = FormaDePagoFactory(activo=True)
    user = UserFactory()
    DocumentoSeparadoAbono.objects.create(
        documento=doc,
        forma_pago=fp,
        valor=Decimal("3000"),
        numero_recibo="RC-001",
        usuario=user,
        anulado=False,
    )
    DocumentoSeparadoAbono.objects.create(
        documento=doc,
        forma_pago=fp,
        valor=Decimal("2000"),
        numero_recibo="RC-002",
        usuario=user,
        anulado=True,
    )
    assert SeparadoDocumentoService.total_abonado_vigente(doc.id) == Decimal("3000")


def test_saldo_pendiente_y_no_negativo():
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo, tot_gran_total=Decimal("5000"))
    fp = FormaDePagoFactory(activo=True)
    user = UserFactory()
    DocumentoSeparadoAbono.objects.create(
        documento=doc,
        forma_pago=fp,
        valor=Decimal("2000"),
        numero_recibo="RC-1",
        usuario=user,
    )
    assert SeparadoDocumentoService.saldo_pendiente(doc) == Decimal("3000")

    DocumentoSeparadoAbono.objects.create(
        documento=doc,
        forma_pago=fp,
        valor=Decimal("4000"),
        numero_recibo="RC-2",
        usuario=user,
    )
    assert SeparadoDocumentoService.saldo_pendiente(doc) == Decimal("0")


def test_inicializar_estado_solo_una_vez():
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo, estado_separado=None)
    SeparadoDocumentoService.inicializar_estado_al_cerrar_edicion(doc)
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.ACTIVO

    doc.estado_separado = EstadoSeparadoChoices.COMPLETADO
    doc.save(update_fields=["estado_separado"])
    SeparadoDocumentoService.inicializar_estado_al_cerrar_edicion(doc)
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.COMPLETADO


def test_recalcular_estado_activo_y_completado():
    tipo = tipo_separado()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tot_gran_total=Decimal("10000"),
        estado_separado=EstadoSeparadoChoices.ACTIVO,
    )
    fp = FormaDePagoFactory(activo=True)
    user = UserFactory()
    DocumentoSeparadoAbono.objects.create(
        documento=doc,
        forma_pago=fp,
        valor=Decimal("4000"),
        numero_recibo="RC-A",
        usuario=user,
    )
    SeparadoDocumentoService.recalcular_estado_por_abonos(doc)
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.ACTIVO

    DocumentoSeparadoAbono.objects.create(
        documento=doc,
        forma_pago=fp,
        valor=Decimal("6000"),
        numero_recibo="RC-B",
        usuario=user,
    )
    SeparadoDocumentoService.recalcular_estado_por_abonos(doc)
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.COMPLETADO


def test_recalcular_no_toca_facturado_ni_cancelado():
    tipo = tipo_separado()
    for estado in (
        EstadoSeparadoChoices.FACTURADO,
        EstadoSeparadoChoices.CANCELADO,
    ):
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tot_gran_total=Decimal("1000"),
            estado_separado=estado,
        )
        SeparadoDocumentoService.recalcular_estado_por_abonos(doc)
        doc.refresh_from_db()
        assert doc.estado_separado == estado


def test_validar_origen_facturar_requiere_completado_y_saldo_cero():
    tipo = tipo_separado()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tot_gran_total=Decimal("1000"),
        estado_separado=EstadoSeparadoChoices.ACTIVO,
    )
    with pytest.raises(SeparadoEstadoInvalidoError):
        SeparadoDocumentoService.validar_origen_listo_para_facturar(doc)

    doc.estado_separado = EstadoSeparadoChoices.COMPLETADO
    doc.save(update_fields=["estado_separado"])
    with pytest.raises(SeparadoEstadoInvalidoError):
        SeparadoDocumentoService.validar_origen_listo_para_facturar(doc)

    fp = FormaDePagoFactory(activo=True)
    DocumentoSeparadoAbono.objects.create(
        documento=doc,
        forma_pago=fp,
        valor=Decimal("1000"),
        numero_recibo="RC-OK",
        usuario=UserFactory(),
    )
    SeparadoDocumentoService.validar_origen_listo_para_facturar(doc)


def test_marcar_facturado_vincula_factura():
    tipo = tipo_separado()
    origen = DocumentoFactory(
        tipo_de_documento=tipo,
        estado_separado=EstadoSeparadoChoices.COMPLETADO,
    )
    factura = DocumentoFactory(
        tipo_de_documento=TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
        )
    )
    SeparadoDocumentoService.marcar_facturado(origen, factura)
    origen.refresh_from_db()
    assert origen.estado_separado == EstadoSeparadoChoices.FACTURADO
    assert origen.documento_factura_separado_id == factura.id
    assert origen.estado_pago == EstadoPagoChoices.PAGADO


def test_tipos_destino_permitidos_filtra_queryset():
    tipo_sep = tipo_separado()
    fv1 = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
        codigo="FV1TST",
    )
    fv2 = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
        codigo="FV2TST",
    )
    assert SeparadoDocumentoService.tipos_destino_permitidos_ids(tipo_sep.id) is None
    rem = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_REMISION_VENTA,
        activo=True,
        codigo="REMTST",
    )
    qs_sin = SeparadoDocumentoService.queryset_tipos_destino_factura_venta(tipo_sep)
    ids_sin = list(qs_sin.values_list("id", flat=True))
    assert fv1.id in ids_sin
    assert rem.id in ids_sin

    TipoDocumentoGeneracionDestino.objects.create(
        tipo_documento_origen=tipo_sep,
        tipo_documento_destino=fv1,
    )
    assert SeparadoDocumentoService.tipos_destino_permitidos_ids(tipo_sep.id) == [
        fv1.id
    ]
    qs_con = SeparadoDocumentoService.queryset_tipos_destino_factura_venta(tipo_sep)
    ids = list(qs_con.values_list("id", flat=True))
    assert ids == [fv1.id]
    assert fv2.id not in ids


def test_listar_tipos_destino_factura_venta_payload():
    tipo_sep = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo_sep)
    fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
        codigo="FVLIST",
    )
    TipoDocumentoGeneracionDestino.objects.create(
        tipo_documento_origen=tipo_sep,
        tipo_documento_destino=fv,
    )
    out = SeparadoDocumentoService.listar_tipos_destino_factura_venta(doc.id)
    assert len(out["data"]) == 1
    assert out["data"][0]["id"] == fv.id
    assert out["data"][0]["codigo"] == "FVLIST"
