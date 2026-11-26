"""
Tests integración — procesar un tercero (crear doc + pagar).
"""

# pylint: disable=redefined-outer-name

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.facturacion_masiva_keys import (
    CONFIG_USAR_FACTURACION_MASIVA,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoInterfazContabilidadChoices,
    EstadoInterfazCxcChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    ModoInterfazContabilidadChoices,
    ModoInterfazCxcChoices,
)
from ewoa.inventory.models.facturacion_masiva import (
    EstadoFacturacionMasivaDetalle,
    FacturacionMasivaEjecucion,
    FacturacionMasivaEjecucionDetalle,
    FacturacionMasivaPeriodoFacturado,
    FacturacionMasivaTerceroConfig,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    TipoDocumentoConsecutivo,
    TipoDocumentoValorPredeterminado,
)
from ewoa.inventory.services.facturacion_masiva_config_service import (
    FacturacionMasivaConfigService,
)
from ewoa.inventory.services.facturacion_masiva_ejecucion_service import (
    FacturacionMasivaEjecucionService,
)
from ewoa.inventory.services.facturacion_masiva_proceso_tercero_service import (
    FacturacionMasivaProcesoTerceroService,
    _detalle_documento_exito,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def activar_modulo_masiva():
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_USAR_FACTURACION_MASIVA,
        defaults={"valor_booleano": True},
    )


def _tipo_con_pago():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        cab_req_vendedor=CabReqTipoDocumentoChoices.NO,
        cab_req_documento_externo=CabReqTipoDocumentoChoices.NO,
        cab_req_dir_despacho=CabReqTipoDocumentoChoices.NO,
        cab_req_orden_de_compra=CabReqTipoDocumentoChoices.NO,
        cab_req_contrato=CabReqTipoDocumentoChoices.NO,
        cab_req_observacion=CabReqTipoDocumentoChoices.NO,
        det_req_tarifa_iva=CabReqTipoDocumentoChoices.NO,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.NO,
        det_req_observacion=CabReqTipoDocumentoChoices.NO,
        es_documento_electronico=False,
        afecta_inventario=False,
        activo=True,
    )
    fp = FormaDePagoFactory(activo=True, para_ventas=True)
    TipoDocumentoValorPredeterminado.objects.create(
        tipo_documento=tipo,
        forma_de_pago=fp,
    )
    return tipo, fp


def test_procesar_detalle_ignora_dia_caja_con_proceso_diario(admin):
    """La cola masiva no exige turno POS abierto (CONDIA_007)."""
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="usa_proceso_diario",
        defaults={"valor_booleano": True},
    )
    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo="PRC0", activo=True)
    tipo, _fp = _tipo_con_pago()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo,
        bodega=bodega,
        consecutivo=0,
    )
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=False)
    FacturacionMasivaConfigService.guardar_tercero_config(
        admin,
        tercero_id=tercero.id,
        productos=[{"producto_id": producto.id, "precio_unitario": "5000"}],
    )
    cfg = FacturacionMasivaTerceroConfig.objects.get(tercero=tercero)
    ejecucion = FacturacionMasivaEjecucion.objects.create(
        usuario_id=admin.id,
        fecha_factura=date(2026, 11, 10),
        anio=2026,
        mes=11,
        tipo_documento=tipo,
        prefijo=bodega.prefijo,
    )
    detalle = FacturacionMasivaEjecucionDetalle.objects.create(
        ejecucion=ejecucion,
        tercero=tercero,
        config=cfg,
        estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
    )
    resultado = FacturacionMasivaProcesoTerceroService.procesar_detalle(admin, detalle)
    assert resultado.estado == EstadoFacturacionMasivaDetalle.CORRECTO
    assert resultado.documento_id is not None


def test_detalle_exito_usa_estado_real_cxc_y_contabilidad():
    tipo = TipoDocumentoFactory(
        modo_interfaz_cxc=ModoInterfazCxcChoices.INTERFAZ_CXC,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        es_documento_electronico=True,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo,
        estado_pago=EstadoPagoChoices.PAGADO,
        estado_interfaz_cxc=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
    )
    texto = _detalle_documento_exito(documento)
    assert "Pagado" in texto
    assert "CxC" not in texto
    assert "Contabilidad en proceso" in texto
    assert "contabilizada/DIAN" not in texto


def test_procesar_detalle_crea_factura_pagada_y_trazabilidad(admin):
    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo="PRC1", activo=True)
    tipo, _fp = _tipo_con_pago()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo,
        bodega=bodega,
        consecutivo=0,
    )
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=False)
    FacturacionMasivaConfigService.guardar_tercero_config(
        admin,
        tercero_id=tercero.id,
        productos=[{"producto_id": producto.id, "precio_unitario": "12000"}],
    )
    cfg = FacturacionMasivaTerceroConfig.objects.get(tercero=tercero)
    ejecucion = FacturacionMasivaEjecucion.objects.create(
        usuario_id=admin.id,
        fecha_factura=date(2026, 11, 1),
        anio=2026,
        mes=11,
        tipo_documento=tipo,
        prefijo=bodega.prefijo,
        observacion="Cuota noviembre",
    )
    detalle = FacturacionMasivaEjecucionDetalle.objects.create(
        ejecucion=ejecucion,
        tercero=tercero,
        config=cfg,
        estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
    )

    resultado = FacturacionMasivaProcesoTerceroService.procesar_detalle(admin, detalle)

    assert resultado.estado == EstadoFacturacionMasivaDetalle.CORRECTO
    assert resultado.documento_id is not None
    documento = Documento.objects.get(pk=resultado.documento_id)
    assert documento.tercero_id == tercero.id
    assert documento.numero_documento == 1
    assert documento.es_pagado()
    assert documento.estado_pago == EstadoPagoChoices.PAGADO
    assert DocumentoItem.objects.filter(documento=documento).count() == 1
    assert FacturacionMasivaPeriodoFacturado.objects.filter(
        tercero=tercero, anio=2026, mes=11, documento=documento
    ).exists()
    assert resultado.valor_factura == documento.tot_gran_total
    assert Decimal(str(resultado.valor_factura)) > 0


def test_consecutivos_tras_factura_manual_05(admin):
    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo="PRC5", activo=True)
    tipo, _fp = _tipo_con_pago()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo,
        bodega=bodega,
        consecutivo=5,
    )
    tercero_prev = TerceroFactory(activo=True)
    DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo=bodega.prefijo,
        numero_documento=5,
        tercero=tercero_prev,
    )
    tercero_a = TerceroFactory(activo=True)
    tercero_b = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=False)
    FacturacionMasivaConfigService.guardar_tercero_config(
        admin,
        tercero_id=tercero_a.id,
        productos=[{"producto_id": producto.id, "precio_unitario": "5000"}],
    )
    FacturacionMasivaConfigService.guardar_tercero_config(
        admin,
        tercero_id=tercero_b.id,
        productos=[{"producto_id": producto.id, "precio_unitario": "5000"}],
    )
    cfg_a = FacturacionMasivaTerceroConfig.objects.get(tercero=tercero_a)
    cfg_b = FacturacionMasivaTerceroConfig.objects.get(tercero=tercero_b)
    ejecucion = FacturacionMasivaEjecucion.objects.create(
        usuario_id=admin.id,
        fecha_factura=date(2026, 11, 15),
        anio=2026,
        mes=11,
        tipo_documento=tipo,
        prefijo=bodega.prefijo,
    )
    FacturacionMasivaEjecucionDetalle.objects.create(
        ejecucion=ejecucion,
        tercero=tercero_a,
        config=cfg_a,
        estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
    )
    FacturacionMasivaEjecucionDetalle.objects.create(
        ejecucion=ejecucion,
        tercero=tercero_b,
        config=cfg_b,
        estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
    )
    assert FacturacionMasivaEjecucionService.procesar_siguiente_pendiente(
        admin, ejecucion.id
    )
    assert FacturacionMasivaEjecucionService.procesar_siguiente_pendiente(
        admin, ejecucion.id
    )
    numeros = list(
        Documento.objects.filter(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            numero_documento__in=[6, 7],
        )
        .order_by("numero_documento")
        .values_list("numero_documento", flat=True)
    )
    assert numeros == [6, 7]


def test_procesar_detalle_producto_inactivo_registra_error(admin):
    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo="PRC2", activo=True)
    tipo, _ = _tipo_con_pago()
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo, bodega=bodega, consecutivo=0
    )
    tercero = TerceroFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=False)
    FacturacionMasivaConfigService.guardar_tercero_config(
        admin,
        tercero_id=tercero.id,
        productos=[{"producto_id": producto.id, "precio_unitario": "1000"}],
    )
    producto.activo = False
    producto.save(update_fields=["activo"])
    cfg = FacturacionMasivaTerceroConfig.objects.get(tercero=tercero)
    ejecucion = FacturacionMasivaEjecucion.objects.create(
        usuario_id=admin.id,
        fecha_factura=date(2026, 11, 1),
        anio=2026,
        mes=11,
        tipo_documento=tipo,
        prefijo=bodega.prefijo,
    )
    detalle = FacturacionMasivaEjecucionDetalle.objects.create(
        ejecucion=ejecucion,
        tercero=tercero,
        config=cfg,
        estado=EstadoFacturacionMasivaDetalle.PENDIENTE,
    )
    resultado = FacturacionMasivaProcesoTerceroService.procesar_detalle(admin, detalle)
    assert resultado.estado == EstadoFacturacionMasivaDetalle.ERROR
    assert "inactivo" in resultado.detalle.lower()
    assert not Documento.objects.filter(tercero=tercero).exists()
