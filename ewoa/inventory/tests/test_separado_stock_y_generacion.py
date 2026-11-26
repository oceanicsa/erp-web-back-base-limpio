"""Separado: stock vs FV, líneas duplicadas, generación parcial y pagos."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_generacion import (
    DocumentoGeneracionCantidadInvalidaError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError
from ewoa.inventory.errors.errores_separado import SeparadoInventarioInsuficienteError
from ewoa.inventory.models.documentos import (
    EstadoEdicionChoices,
    EstadoPagoChoices,
    EstadoSeparadoChoices,
)
from ewoa.inventory.models.separado import DocumentoSeparadoAbono
from ewoa.inventory.models.tipo_documento import TipoDocumentoConsecutivo
from ewoa.inventory.services.documento_generacion_service import (
    DocumentoGeneracionService,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.separado_inventario_service import (
    SeparadoInventarioService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.inventory.tests.separado_test_utils import (
    activar_validacion_existencias,
    saldo_fisico,
    tipo_separado,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


class _PayloadSerializer:
    def __init__(self, data):
        self.initial_data = data


def _tipo_fv():
    return TipoDocumentoFactory(
        codigo=f"FV{uuid4().hex[:4].upper()}",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        afecta_inventario=True,
        es_documento_electronico=False,
        cab_req_forma_pago=TipoDocumentoConstants.CAB_REQ_NO,
    )


def test_fv_respeta_stock_comprometido_por_separado():
    activar_validacion_existencias()
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True, activo=True)
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(tipo_de_documento=tipo_sep, fecha=date(2026, 6, 1))
    saldo_fisico(sep, bodega, producto, "10")
    DocumentoItemFactory(
        documento=sep,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("8"),
    )
    SeparadoInventarioService.comprometer_documento_cerrado(sep)

    tipo_fv = _tipo_fv()
    fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        fecha=date(2026, 6, 1),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
    )
    data = {
        "documento": fv.id,
        "producto": producto.id,
        "bodega": bodega.id,
        "cantidad": "8",
        "precio_unitario": "100",
    }
    with pytest.raises(DocumentoItemCreateError):
        DocumentoItemService._validar_existencias_venta(data, fv)


def test_dos_lineas_mismo_producto_superan_fisico_al_cerrar():
    activar_validacion_existencias()
    tipo = tipo_separado()
    doc = DocumentoFactory(tipo_de_documento=tipo)
    producto = ProductoFactory(maneja_existencias=True)
    bodega = BodegaFactory(maneja_existencias=True)
    saldo_fisico(doc, bodega, producto, "10")
    DocumentoItemFactory(
        documento=doc, producto=producto, bodega=bodega, cantidad=Decimal("6")
    )
    DocumentoItemFactory(
        documento=doc, producto=producto, bodega=bodega, cantidad=Decimal("6")
    )
    with pytest.raises(SeparadoInventarioInsuficienteError):
        SeparadoInventarioService.comprometer_documento_cerrado(doc)


def test_cantidad_invalida_en_generacion_separado_no_500(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory()
    bodega = BodegaFactory(activo=True)
    producto = ProductoFactory(activo=True)
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        tercero=tercero,
        fecha=date(2024, 6, 15),
        estado_separado=EstadoSeparadoChoices.COMPLETADO,
        tot_gran_total=Decimal("1000"),
    )
    it = DocumentoItemFactory(
        documento=sep,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("1000"),
    )
    DocumentoSeparadoAbono.objects.create(
        documento=sep,
        forma_pago=FormaDePagoFactory(activo=True, para_ventas=True),
        valor=Decimal("1000"),
        numero_recibo="RC-INV",
        usuario=UserFactory(),
        bodega=bodega,
        fecha=date(2024, 6, 15),
    )
    tipo_fv = _tipo_fv()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo_fv, bodega=bodega, consecutivo=1
    )
    with pytest.raises(DocumentoGeneracionCantidadInvalidaError):
        DocumentoGeneracionService.generar(
            admin,
            {
                "documento_origen_id": sep.id,
                "bodega_id": bodega.id,
                "crear_nuevo": True,
                "tipo_documento_destino_id": tipo_fv.id,
                "prefijo": bodega.prefijo,
                "fecha": "2024-06-15",
                "items": [
                    {
                        "item_origen_id": it.id,
                        "cantidad_a_procesar": "no-es-numero",
                    },
                ],
            },
        )


def test_generacion_parcial_separado_rechazada(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory()
    bodega = BodegaFactory(activo=True)
    producto = ProductoFactory(activo=True)
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        tercero=tercero,
        fecha=date(2024, 6, 15),
        estado_separado=EstadoSeparadoChoices.COMPLETADO,
        tot_gran_total=Decimal("3000"),
    )
    it = DocumentoItemFactory(
        documento=sep,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("3"),
        precio_unitario=Decimal("1000"),
    )
    DocumentoSeparadoAbono.objects.create(
        documento=sep,
        forma_pago=FormaDePagoFactory(activo=True, para_ventas=True),
        valor=Decimal("3000"),
        numero_recibo="RC-PAR",
        usuario=UserFactory(),
        bodega=bodega,
        fecha=date(2024, 6, 15),
    )
    tipo_fv = _tipo_fv()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo_fv, bodega=bodega, consecutivo=1
    )
    with pytest.raises(DocumentoGeneracionCantidadInvalidaError):
        DocumentoGeneracionService.generar(
            admin,
            {
                "documento_origen_id": sep.id,
                "bodega_id": bodega.id,
                "crear_nuevo": True,
                "tipo_documento_destino_id": tipo_fv.id,
                "prefijo": bodega.prefijo,
                "fecha": "2024-06-15",
                "items": [
                    {"item_origen_id": it.id, "cantidad_a_procesar": Decimal("1")},
                ],
            },
        )


def test_generar_separado_crea_pagos_desde_abonos(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory()
    bodega = BodegaFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=False)
    user = admin
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        tercero=tercero,
        fecha=date(2024, 6, 15),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_separado=EstadoSeparadoChoices.COMPLETADO,
        tot_gran_total=Decimal("1000"),
    )
    it = DocumentoItemFactory(
        documento=sep,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("1000"),
    )
    forma = FormaDePagoFactory(activo=True, para_ventas=True)
    DocumentoSeparadoAbono.objects.create(
        documento=sep,
        forma_pago=forma,
        valor=Decimal("1000"),
        numero_recibo="RC-PAY",
        usuario=UserFactory(),
        bodega=bodega,
        fecha=date(2024, 6, 15),
    )
    tipo_fv = _tipo_fv()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo_fv, bodega=bodega, consecutivo=1
    )
    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": sep.id,
            "bodega_id": bodega.id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": tipo_fv.id,
            "prefijo": bodega.prefijo,
            "fecha": "2024-06-15",
            "items": [
                {"item_origen_id": it.id, "cantidad_a_procesar": Decimal("1")},
            ],
        },
    )
    dest_id = result["data"]["documento_destino"]["id"]
    from ewoa.inventory.models.documentos import Documento

    dest = Documento.objects.get(id=dest_id)
    assert dest.estado_pago == EstadoPagoChoices.PAGADO
    assert dest.documentos_pagos.filter(es_aplicacion_abono_separado=True).exists()

    from ewoa.pos.services.cuadre_caja_payload import (
        CuadreCajaContextoOperativo,
        construir_cuadre_caja_payload,
    )

    ctx = CuadreCajaContextoOperativo(
        fecha=date(2024, 6, 15), bodega=bodega, control=None
    )
    cuadre = construir_cuadre_caja_payload(ctx)
    fac = Decimal(cuadre["totales_cuadre"]["total_facturacion"])
    ri = Decimal(cuadre["totales_cuadre"]["total_recibos_ingreso"])
    assert fac == Decimal("0")
    assert ri >= Decimal("1000")


def test_generar_sobre_fv_existente_aplica_abonos_y_cuadre(admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory()
    bodega = BodegaFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=False)
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        tercero=tercero,
        fecha=date(2024, 6, 15),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        estado_separado=EstadoSeparadoChoices.COMPLETADO,
        tot_gran_total=Decimal("1000"),
    )
    it = DocumentoItemFactory(
        documento=sep,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("1000"),
    )
    DocumentoSeparadoAbono.objects.create(
        documento=sep,
        forma_pago=FormaDePagoFactory(activo=True, para_ventas=True),
        valor=Decimal("1000"),
        numero_recibo="RC-EX",
        usuario=UserFactory(),
        bodega=bodega,
        fecha=date(2024, 6, 15),
    )
    tipo_fv = _tipo_fv()
    fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        fecha=date(2024, 6, 15),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
    )
    DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": sep.id,
            "bodega_id": bodega.id,
            "crear_nuevo": False,
            "documento_destino_id": fv.id,
            "items": [
                {"item_origen_id": it.id, "cantidad_a_procesar": Decimal("1")},
            ],
        },
    )
    from ewoa.inventory.models.documentos import Documento

    fv.refresh_from_db()
    assert fv.documentos_pagos.filter(es_aplicacion_abono_separado=True).exists()
    assert fv.estado_pago == EstadoPagoChoices.PAGADO

    from ewoa.pos.services.cuadre_caja_payload import (
        CuadreCajaContextoOperativo,
        construir_cuadre_caja_payload,
    )

    ctx = CuadreCajaContextoOperativo(
        fecha=date(2024, 6, 15), bodega=bodega, control=None
    )
    cuadre = construir_cuadre_caja_payload(ctx)
    assert Decimal(cuadre["totales_cuadre"]["total_facturacion"]) == Decimal("0")
    assert Decimal(cuadre["totales_cuadre"]["total_recibos_ingreso"]) >= Decimal("1000")


def test_pagar_saldo_tras_pago_aplicacion_separado_no_duplica_cuadre(admin):
    """Saldo pendiente = total FV menos pagos de aplicación de abono."""
    from ewoa.inventory.models.documentos import DocumentoPago
    from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
    from ewoa.inventory.services.documento_services import DocumentoService

    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory()
    bodega = BodegaFactory(activo=True)
    forma_anticipo = FormaDePagoFactory(activo=True, para_ventas=True)
    tipo_fv = TipoDocumentoFactory(
        codigo=f"FV{uuid4().hex[:4].upper()}",
        activo=True,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        es_documento_electronico=False,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
    )
    dest = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        fecha=date(2024, 6, 15),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        tot_gran_total=Decimal("10000"),
    )
    DocumentoItemFactory(
        documento=dest,
        producto=ProductoFactory(activo=True),
        bodega=bodega,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("10000"),
    )
    DocumentoPago.objects.create(
        documento=dest,
        forma_pago=forma_anticipo,
        valor_pago=Decimal("3000"),
        usuario=admin,
        es_aplicacion_abono_separado=True,
    )
    tipo_sep = tipo_separado()
    sep = DocumentoFactory(
        tipo_de_documento=tipo_sep,
        tercero=tercero,
        fecha=date(2024, 6, 15),
        tot_gran_total=Decimal("10000"),
    )
    DocumentoSeparadoAbono.objects.create(
        documento=sep,
        forma_pago=forma_anticipo,
        valor=Decimal("3000"),
        numero_recibo="RC-CUADRE",
        usuario=admin,
        bodega=bodega,
        fecha=date(2024, 6, 15),
    )

    assert DocumentoService._saldo_pendiente_pago(dest) == Decimal("7000.00")

    DocumentoService.pagar_documento(
        admin,
        dest.id,
        {"pagos": [{"forma_pago": forma_anticipo.id, "valor_pago": "7000.00"}]},
    )
    dest.refresh_from_db()
    assert dest.estado_pago == EstadoPagoChoices.PAGADO
    assert dest.documentos_pagos.filter(es_aplicacion_abono_separado=False).count() == 1
    assert dest.documentos_pagos.filter(es_aplicacion_abono_separado=True).count() == 1
