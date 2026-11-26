"""
Historial diseño B incluye FC solo con líneas de gasto (HU-02).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.http import QueryDict

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.tests.factories import DocumentoCtFactory
from ewoa.inventory.constants.separado_constants import EstadoSeparadoChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoInterfazCxcChoices,
    EstadoInterfazContabilidadChoices,
    OrigenChoices,
)
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.tipo_documento import (
    ModoInterfazContabilidadChoices,
    TipoDocumento,
)
from ewoa.inventory.services.gasto_documento_services import GastoDocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.tests.separado_test_utils import tipo_separado
from ewoa.pos.services.facturas_detalladas_pos_service import (
    FacturasDetalladasPosParams,
    FacturasDetalladasPosService,
)
from ewoa.pos.services.historial_documentos_movimientos_service import (
    HistorialDocumentosMovimientosService,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def bodega_fc():
    return BodegaFactory(prefijo="GAS", activo=True)


@pytest.fixture
def tipo_fc():
    tipo = TipoDocumento.objects.filter(codigo="FCP").first()
    if tipo is not None:
        return tipo
    return TipoDocumentoFactory(
        codigo="FCP",
        descripcion="Factura compra prueba",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        afecta_inventario=True,
    )


@pytest.fixture
def gasto_catalogo():
    cat = CategoriaGasto.objects.filter(codigo="ADM").first()
    if cat is None:
        cat = CategoriaGasto.objects.create(
            codigo="ADM", nombre="Administrativos", activo=True
        )
    g = Gasto.objects.filter(codigo="G000099").first()
    if g is None:
        g = Gasto.objects.create(
            codigo="G000099",
            nombre="Servicios públicos",
            categoria=cat,
            activo=True,
        )
    return g


def test_historial_incluye_documento_solo_con_gastos(
    admin, bodega_fc, tipo_fc, gasto_catalogo
):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        prefijo=bodega_fc.prefijo,
        fecha=date(2024, 6, 15),
        anulado=False,
        tot_gran_total=Decimal("119000"),
    )
    GastoDocumentoService.adicionar(
        admin,
        {
            "documento_id": doc.id,
            "gasto_id": gasto_catalogo.id,
            "valor_base": "100000",
            "porcentaje_iva": "19",
        },
    )

    params = FacturasDetalladasPosParams(
        fecha_inicial=date(2024, 6, 1),
        fecha_final=date(2024, 6, 30),
        bodega_id=bodega_fc.id,
        tipos_doc=(tipo_fc.id,),
        formas_pago=(),
        facturas_sin_pagar=False,
        documentos_sin_enviar_dian=False,
        mesa_asignada=None,
    )
    out = HistorialDocumentosMovimientosService.generar(admin, params)
    documentos = out["data"]["documentos"]

    assert len(documentos) == 1
    assert documentos[0]["documento_id"] == doc.id
    assert documentos[0]["items"] == []
    assert documentos[0]["items_count"] == 0


def test_historial_filtra_documentos_recibidos_por_correo(
    admin, bodega_fc, tipo_fc, gasto_catalogo
):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    doc_correo = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        prefijo=bodega_fc.prefijo,
        fecha=date(2024, 6, 10),
        anulado=False,
        origen=OrigenChoices.EMAIL,
        tot_gran_total=Decimal("119000"),
    )
    doc_manual = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        prefijo=bodega_fc.prefijo,
        fecha=date(2024, 6, 11),
        anulado=False,
        origen=OrigenChoices.DIGITADO,
        tot_gran_total=Decimal("50000"),
    )
    for doc in (doc_correo, doc_manual):
        GastoDocumentoService.adicionar(
            admin,
            {
                "documento_id": doc.id,
                "gasto_id": gasto_catalogo.id,
                "valor_base": "100000",
                "porcentaje_iva": "19",
            },
        )

    params = FacturasDetalladasPosParams(
        fecha_inicial=date(2024, 6, 1),
        fecha_final=date(2024, 6, 30),
        bodega_id=bodega_fc.id,
        tipos_doc=(tipo_fc.id,),
        formas_pago=(),
        facturas_sin_pagar=False,
        documentos_sin_enviar_dian=False,
        mesa_asignada=None,
        origen_correo=True,
    )
    out = HistorialDocumentosMovimientosService.generar(admin, params)
    documentos = out["data"]["documentos"]
    ids = {item["documento_id"] for item in documentos}

    assert doc_correo.id in ids
    assert doc_manual.id not in ids
    assert documentos[0]["es_recibida_correo"] is True


def test_historial_filtra_pago_en_linea(admin, bodega_fc, tipo_fc, gasto_catalogo):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    doc_qr = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        prefijo=bodega_fc.prefijo,
        fecha=date(2024, 6, 12),
        anulado=False,
        qr_pagado=True,
        tot_gran_total=Decimal("30000"),
    )
    doc_caja = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        prefijo=bodega_fc.prefijo,
        fecha=date(2024, 6, 13),
        anulado=False,
        qr_pagado=False,
        tot_gran_total=Decimal("10000"),
    )
    for doc in (doc_qr, doc_caja):
        GastoDocumentoService.adicionar(
            admin,
            {
                "documento_id": doc.id,
                "gasto_id": gasto_catalogo.id,
                "valor_base": "10000",
                "porcentaje_iva": "0",
            },
        )

    params = FacturasDetalladasPosParams(
        fecha_inicial=date(2024, 6, 1),
        fecha_final=date(2024, 6, 30),
        bodega_id=bodega_fc.id,
        tipos_doc=(tipo_fc.id,),
        formas_pago=(),
        facturas_sin_pagar=False,
        documentos_sin_enviar_dian=False,
        mesa_asignada=None,
        pago_en_linea=True,
    )
    out = HistorialDocumentosMovimientosService.generar(admin, params)
    ids = {item["documento_id"] for item in out["data"]["documentos"]}

    assert doc_qr.id in ids
    assert doc_caja.id not in ids


def _params_historial(bodega, tipos):
    return FacturasDetalladasPosParams(
        fecha_inicial=date(2024, 6, 1),
        fecha_final=date(2024, 6, 30),
        bodega_id=bodega.id,
        tipos_doc=tuple(tipo.id for tipo in tipos),
        formas_pago=(),
        facturas_sin_pagar=False,
        documentos_sin_enviar_dian=False,
        mesa_asignada=None,
    )


def _doc_gasto(admin, bodega, tipo, gasto, *, estado_interfaz, dia):
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo=bodega.prefijo,
        fecha=date(2024, 6, dia),
        anulado=False,
        tot_gran_total=Decimal("119000"),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_interfaz_contabilidad=(EstadoInterfazContabilidadChoices.SIN_INTERFAZAR),
    )
    GastoDocumentoService.adicionar(
        admin,
        {
            "documento_id": doc.id,
            "gasto_id": gasto.id,
            "valor_base": "100000",
            "porcentaje_iva": "19",
        },
    )
    doc.estado_edicion = EstadoEdicionChoices.EDICION_CERRADA
    doc.save(update_fields=["estado_edicion"])
    if estado_interfaz != EstadoInterfazContabilidadChoices.SIN_INTERFAZAR:
        doc.estado_interfaz_contabilidad = estado_interfaz
        doc.save(update_fields=["estado_interfaz_contabilidad"])
    return doc


def test_historial_expone_estado_contabilizacion(admin, bodega_fc, gasto_catalogo):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tipo_sin = TipoDocumentoFactory(
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.SIN_INTERFAZ,
    )
    tipo_ctb = TipoDocumentoFactory(
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        modo_interfaz_contabilidad=(
            ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
        ),
    )
    sin_interfaz = EstadoInterfazContabilidadChoices.SIN_INTERFAZAR
    doc_no = _doc_gasto(
        admin,
        bodega_fc,
        tipo_sin,
        gasto_catalogo,
        estado_interfaz=sin_interfaz,
        dia=10,
    )
    doc_pend = _doc_gasto(
        admin,
        bodega_fc,
        tipo_ctb,
        gasto_catalogo,
        estado_interfaz=sin_interfaz,
        dia=11,
    )
    doc_ok = _doc_gasto(
        admin,
        bodega_fc,
        tipo_ctb,
        gasto_catalogo,
        estado_interfaz=EstadoInterfazContabilidadChoices.INTERFAZADO,
        dia=12,
    )
    doc_asiento = _doc_gasto(
        admin,
        bodega_fc,
        tipo_ctb,
        gasto_catalogo,
        estado_interfaz=sin_interfaz,
        dia=13,
    )
    DocumentoCtFactory(documento_inv_origen=doc_asiento, usuario=admin)
    doc_proceso = _doc_gasto(
        admin,
        bodega_fc,
        tipo_ctb,
        gasto_catalogo,
        estado_interfaz=EstadoInterfazContabilidadChoices.EN_PROCESO,
        dia=14,
    )

    out = HistorialDocumentosMovimientosService.generar(
        admin, _params_historial(bodega_fc, (tipo_sin, tipo_ctb))
    )
    por_id = {item["documento_id"]: item for item in out["data"]["documentos"]}

    assert por_id[doc_no.id]["estado_contabilizacion"] == "no_aplica"
    assert por_id[doc_no.id]["estado_contabilizacion_desc"] == ""
    assert por_id[doc_no.id]["puede_contabilizar"] is False

    assert por_id[doc_pend.id]["estado_contabilizacion"] == "pendiente"
    assert (
        por_id[doc_pend.id]["estado_contabilizacion_desc"]
        == "Por contabilizar"
    )
    assert por_id[doc_pend.id]["puede_contabilizar"] is True

    assert por_id[doc_ok.id]["estado_contabilizacion"] == "contabilizado"
    assert por_id[doc_ok.id]["estado_contabilizacion_desc"] == "Contabilizado"
    assert por_id[doc_ok.id]["puede_contabilizar"] is False

    assert por_id[doc_asiento.id]["estado_contabilizacion"] == "contabilizado"
    assert por_id[doc_asiento.id]["puede_contabilizar"] is False

    assert por_id[doc_proceso.id]["estado_contabilizacion"] == "pendiente"
    # EN_PROCESO stuck (cola falló / publish) → permitir Contabilizar manual
    assert por_id[doc_proceso.id]["puede_contabilizar"] is True


def test_historial_ct_anulado_muestra_pendiente_contabilizar(
    admin, bodega_fc, gasto_catalogo
):
    """
    Tras revertir CT, el historial no debe seguir mostrando Contabilizado.
    """
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tipo_ctb = TipoDocumentoFactory(
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        modo_interfaz_contabilidad=(
            ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
        ),
    )
    doc = _doc_gasto(
        admin,
        bodega_fc,
        tipo_ctb,
        gasto_catalogo,
        estado_interfaz=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
        dia=15,
    )
    DocumentoCtFactory(documento_inv_origen=doc, usuario=admin, anulado=True)

    out = HistorialDocumentosMovimientosService.generar(
        admin, _params_historial(bodega_fc, (tipo_ctb,))
    )
    por_id = {item["documento_id"]: item for item in out["data"]["documentos"]}
    assert por_id[doc.id]["estado_contabilizacion"] == "pendiente"
    assert por_id[doc.id]["puede_contabilizar"] is True


def test_params_historial_acepta_tipo_nota_credito_venta(bodega_fc):
    tipo_nc = TipoDocumentoFactory(
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    )
    qp = QueryDict(mutable=True)
    qp["fecha_desde"] = "2026-09-20"
    qp["fecha_hasta"] = "2026-09-21"
    qp["bodega"] = str(bodega_fc.id)
    qp["tipos_doc"] = str(tipo_nc.id)

    params = HistorialDocumentosMovimientosService.params_desde_query(qp)

    assert params.tipos_doc == (tipo_nc.id,)


def test_historial_separado_estado_y_sin_contabilizar(admin, bodega_fc):
    tipo_sep = tipo_separado(
        modo_interfaz_contabilidad=(
            ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
        ),
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        prefijo=bodega_fc.prefijo,
        fecha=date(2024, 6, 18),
        estado_separado=EstadoSeparadoChoices.COMPLETADO,
        anulado=False,
    )
    payload = FacturasDetalladasPosService._serializar_documento(
        doc,
        bodega_fc.id,
        user=admin,
        incluir_items=False,
        incluir_estado_contabilidad=True,
    )

    assert payload["clase_documento"] == TipoDocumentoConstants.CLASE_SEPARADO_VENTA
    assert payload["estado_separado"] == EstadoSeparadoChoices.COMPLETADO
    assert payload["estado_separado_desc"] == "Completado"
    assert payload["puede_contabilizar"] is False
    assert payload["estado_contabilizacion"] == "no_aplica"


def test_serializar_documento_expone_estado_interfaz_cartera(admin, bodega_fc, tipo_fc):
    from ewoa.inventory.models.documentos import EstadoInterfazCxpChoices

    doc = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        prefijo=bodega_fc.prefijo,
        fecha=date(2024, 6, 16),
        estado_interfaz_cxc=EstadoInterfazCxcChoices.INTERFAZADO,
        estado_interfaz_cxp=EstadoInterfazCxpChoices.INTERFAZADO,
    )
    payload = FacturasDetalladasPosService._serializar_documento(
        doc,
        bodega_fc.id,
        user=admin,
        incluir_items=False,
    )

    assert payload["estado_interfaz_cxc"] == EstadoInterfazCxcChoices.INTERFAZADO
    assert payload["estado_interfaz_cxp"] == EstadoInterfazCxpChoices.INTERFAZADO
