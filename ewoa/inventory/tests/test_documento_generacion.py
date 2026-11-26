"""
Tests — generación de documentos a partir de otros (cotización/pedido/remisión/OC).
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_generacion import (
    DocumentoGeneracionBodegaInvalidaError,
    DocumentoGeneracionCantidadInvalidaError,
    DocumentoGeneracionConversionInvalidaError,
    DocumentoGeneracionDatosInvalidosError,
    DocumentoGeneracionDocumentoAnuladoError,
    DocumentoGeneracionItemBloqueadoError,
    DocumentoGeneracionOrigenConRelacionesError,
    DocumentoGeneracionTerceroDistintoError,
)
from ewoa.inventory.models.documento_item_relacion import DocumentoItemRelacion
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoProcesamientoItemChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqTipoDocumentoChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.serializers.documentos import DocumentoItemSerializer
from ewoa.inventory.services.documento_generacion_service import (
    DocumentoGeneracionService,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

URL = "/api/inventario/documento-generacion/"

pytestmark = pytest.mark.django_db


def _periodo():
    return PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)


def _tipo(clase: int, codigo: str):
    # Naturaleza fija: el factory itera E/S/T y COT/PED/REM no están en
    # get_clases_venta(), así que T disparaba validación de traslado en update_item.
    naturaleza = (
        TipoDocumentoConstants.NATURALEZA_ENTRADA
        if clase
        in (
            TipoDocumentoConstants.CLASE_ORDEN_COMPRA,
            TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        else TipoDocumentoConstants.NATURALEZA_SALIDA
    )
    # Sufijo único: la BD de test puede tener REM/CONK sembrados (kits).
    return TipoDocumentoFactory(
        codigo=f"{codigo}{uuid4().hex[:8].upper()}",
        activo=True,
        clase_documento=clase,
        naturaleza=naturaleza,
        afecta_inventario=False,
        es_documento_electronico=False,
        cab_req_forma_pago=TipoDocumentoConstants.CAB_REQ_NO,
        cab_req_tercero=TipoDocumentoConstants.CAB_REQ_SI_OPCIONAL,
        cab_req_dir_despacho=TipoDocumentoConstants.CAB_REQ_NO,
        cab_req_documento_externo=TipoDocumentoConstants.CAB_REQ_NO,
        cab_req_vendedor=TipoDocumentoConstants.CAB_REQ_NO,
        cab_req_operador_crediticio=(
            TipoDocumentoConstants.CAB_REQ_OPERADOR_CREDITICIO_NO
        ),
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        det_req_descuento_dinero=CabReqTipoDocumentoChoices.SI_OPCIONAL,
    )


def _doc(tipo, tercero, **kwargs):
    defaults = dict(
        tipo_de_documento=tipo,
        fecha=date(2024, 6, 15),
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
        tercero=tercero,
        prefijo="A",
    )
    defaults.update(kwargs)
    return DocumentoFactory(**defaults)


def _item(doc, producto, bodega, cantidad):
    return DocumentoItemFactory(
        documento=doc,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal(str(cantidad)),
        precio_unitario=Decimal("1000"),
        costo_unitario=Decimal("500"),
        descuento_porcentaje=Decimal("0"),
    )


@pytest.fixture
def ctx():
    _periodo()
    tercero = TerceroFactory(identificacion="900111222")
    bodega_origen = BodegaFactory(activo=True)
    bodega_destino = BodegaFactory(activo=True)
    producto = ProductoFactory(activo=True, maneja_existencias=False)

    tipo_cot = _tipo(TipoDocumentoConstants.CLASE_COTIZACION_VENTA, "COT")
    tipo_ped = _tipo(TipoDocumentoConstants.CLASE_PEDIDO_VENTA, "PED")
    tipo_rem = _tipo(TipoDocumentoConstants.CLASE_REMISION_VENTA, "REM")
    tipo_oc = _tipo(TipoDocumentoConstants.CLASE_ORDEN_COMPRA, "OC")
    tipo_fv = _tipo(TipoDocumentoConstants.CLASE_FACTURA_VENTA, "FV")
    tipo_fc = _tipo(TipoDocumentoConstants.CLASE_FACTURA_COMPRA, "FC")

    return {
        "tercero": tercero,
        "bodega_origen": bodega_origen,
        "bodega_destino": bodega_destino,
        "producto": producto,
        "tipo_cot": tipo_cot,
        "tipo_ped": tipo_ped,
        "tipo_rem": tipo_rem,
        "tipo_oc": tipo_oc,
        "tipo_fv": tipo_fv,
        "tipo_fc": tipo_fc,
    }


def _generar_parcial(user, origen, destino, item_origen, bodega_destino, qty):
    return DocumentoGeneracionService.generar(
        user,
        {
            "documento_origen_id": origen.id,
            "bodega_id": bodega_destino.id,
            "crear_nuevo": False,
            "documento_destino_id": destino.id,
            "items": [
                {
                    "item_origen_id": item_origen.id,
                    "cantidad_a_procesar": Decimal(str(qty)),
                }
            ],
        },
    )


# ---------------------------------------------------------------------------
# Conversiones / búsqueda / pendientes
# ---------------------------------------------------------------------------


def test_conversiones_permitidas(api_client, admin):
    api_client.force_authenticate(admin)
    resp = api_client.get(f"{URL}conversiones/")
    assert resp.status_code == 200
    clases = {(x["clase_origen"], x["clase_destino"]) for x in resp.data["data"]}
    C = TipoDocumentoConstants
    assert (C.CLASE_COTIZACION_VENTA, C.CLASE_FACTURA_VENTA) in clases
    assert (C.CLASE_PEDIDO_VENTA, C.CLASE_FACTURA_VENTA) in clases
    assert (C.CLASE_REMISION_VENTA, C.CLASE_FACTURA_VENTA) in clases
    assert (C.CLASE_ORDEN_COMPRA, C.CLASE_FACTURA_COMPRA) in clases
    assert (C.CLASE_SEPARADO_VENTA, C.CLASE_FACTURA_VENTA) in clases


def test_buscar_no_muestra_anulados(api_client, admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    _item(cot, ctx["producto"], ctx["bodega_origen"], 10)
    cot_anul = _doc(ctx["tipo_cot"], ctx["tercero"], anulado=True, numero_documento=99)
    _item(cot_anul, ctx["producto"], ctx["bodega_origen"], 5)

    api_client.force_authenticate(admin)
    resp = api_client.post(
        f"{URL}buscar/",
        {
            "clase_destino": 1,
            "clase_origen": 15,
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
        },
        format="json",
    )
    assert resp.status_code == 200
    ids = {d["id"] for d in resp.data["data"]}
    assert cot.id in ids
    assert cot_anul.id not in ids


def test_items_pendientes_oculta_completados(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 10)
    it.cantidad_procesada = Decimal("10")
    it.cantidad_pendiente = Decimal("0")
    it.estado_procesamiento = EstadoProcesamientoItemChoices.COMPLETO
    it.save(
        update_fields=[
            "cantidad_procesada",
            "cantidad_pendiente",
            "estado_procesamiento",
        ]
    )
    out = DocumentoGeneracionService.listar_items_pendientes(admin, cot.id)
    assert out["data"]["items"] == []


# ---------------------------------------------------------------------------
# CA generación parcial / total / múltiples
# ---------------------------------------------------------------------------


def test_generar_cotizacion_a_fv_parcial(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 100)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])

    _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 20)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("20")
    assert it.cantidad_pendiente == Decimal("80")
    assert it.estado_procesamiento == EstadoProcesamientoItemChoices.PARCIAL
    assert DocumentoItemRelacion.objects.filter(item_origen=it).count() == 1


def test_generar_pedido_completo(admin, ctx):
    ped = _doc(ctx["tipo_ped"], ctx["tercero"])
    it = _item(ped, ctx["producto"], ctx["bodega_origen"], 50)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])

    _generar_parcial(admin, ped, fv, it, ctx["bodega_destino"], 50)
    it.refresh_from_db()
    assert it.estado_procesamiento == EstadoProcesamientoItemChoices.COMPLETO
    assert it.cantidad_pendiente == Decimal("0")


def test_generar_remision_a_fv(admin, ctx):
    rem = _doc(ctx["tipo_rem"], ctx["tercero"])
    it = _item(rem, ctx["producto"], ctx["bodega_origen"], 10)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, rem, fv, it, ctx["bodega_destino"], 10)
    it.refresh_from_db()
    assert it.estado_procesamiento == EstadoProcesamientoItemChoices.COMPLETO


def test_generar_oc_a_fc(admin, ctx):
    oc = _doc(ctx["tipo_oc"], ctx["tercero"])
    it = _item(oc, ctx["producto"], ctx["bodega_origen"], 30)
    fc = _doc(ctx["tipo_fc"], ctx["tercero"])
    _generar_parcial(admin, oc, fc, it, ctx["bodega_destino"], 30)
    it.refresh_from_db()
    assert it.estado_procesamiento == EstadoProcesamientoItemChoices.COMPLETO


def test_facturar_en_tres_momentos(admin, ctx):
    ped = _doc(ctx["tipo_ped"], ctx["tercero"])
    it = _item(ped, ctx["producto"], ctx["bodega_origen"], 100)
    fv1 = _doc(ctx["tipo_fv"], ctx["tercero"], numero_documento=1)
    fv2 = _doc(ctx["tipo_fv"], ctx["tercero"], numero_documento=2)
    fv3 = _doc(ctx["tipo_fv"], ctx["tercero"], numero_documento=3)

    _generar_parcial(admin, ped, fv1, it, ctx["bodega_destino"], 20)
    _generar_parcial(admin, ped, fv2, it, ctx["bodega_destino"], 30)
    _generar_parcial(admin, ped, fv3, it, ctx["bodega_destino"], 50)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("100")
    assert it.estado_procesamiento == EstadoProcesamientoItemChoices.COMPLETO
    assert DocumentoItemRelacion.objects.filter(item_origen=it).count() == 3


def test_exceder_cantidad_falla(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 10)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    with pytest.raises(DocumentoGeneracionCantidadInvalidaError):
        _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 11)


def test_cantidad_negativa_o_cero_falla(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 10)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    with pytest.raises(DocumentoGeneracionCantidadInvalidaError):
        _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 0)
    with pytest.raises(DocumentoGeneracionCantidadInvalidaError):
        _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], -1)


def test_conversion_invalida_falla(admin, ctx):
    """
    Ajuste/movimiento no es origen válido.
    """
    tipo_mov = _tipo(TipoDocumentoConstants.CLASE_MOVIMIENTO, "MOV")
    origen = _doc(tipo_mov, ctx["tercero"])
    it = _item(origen, ctx["producto"], ctx["bodega_origen"], 5)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    with pytest.raises(DocumentoGeneracionConversionInvalidaError):
        _generar_parcial(admin, origen, fv, it, ctx["bodega_destino"], 1)


def test_origen_anulado_falla(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"], anulado=True)
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 5)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    with pytest.raises(DocumentoGeneracionDocumentoAnuladoError):
        _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 1)


def test_bodega_igual_ok_en_cotizacion(admin, ctx):
    """
    Cotización/Pedido permiten misma bodega (RN: distinta solo en Remisión).
    """
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 5)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, cot, fv, it, ctx["bodega_origen"], 1)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("1")


def test_bodega_igual_falla_en_remision(admin, ctx):
    rem = _doc(ctx["tipo_rem"], ctx["tercero"])
    it = _item(rem, ctx["producto"], ctx["bodega_origen"], 5)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    with pytest.raises(DocumentoGeneracionBodegaInvalidaError):
        _generar_parcial(admin, rem, fv, it, ctx["bodega_origen"], 1)


def test_tercero_distinto_falla(admin, ctx):
    otro = TerceroFactory(identificacion="800999888")
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 5)
    fv = _doc(ctx["tipo_fv"], otro)
    with pytest.raises(DocumentoGeneracionTerceroDistintoError):
        _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 1)


def test_dos_origenes_mismo_nit_ok(admin, ctx):
    ped1 = _doc(ctx["tipo_ped"], ctx["tercero"], numero_documento=10)
    ped2 = _doc(ctx["tipo_ped"], ctx["tercero"], numero_documento=11)
    it1 = _item(ped1, ctx["producto"], ctx["bodega_origen"], 5)
    it2 = _item(ped2, ctx["producto"], ctx["bodega_origen"], 7)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, ped1, fv, it1, ctx["bodega_destino"], 5)
    _generar_parcial(admin, ped2, fv, it2, ctx["bodega_destino"], 7)
    assert fv.documentos_items.count() == 2


# ---------------------------------------------------------------------------
# Liberación: eliminar ítem / anular / eliminar documento
# ---------------------------------------------------------------------------


def test_eliminar_item_generado_libera_cantidades(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 100)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 40)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("40")

    item_dest = DocumentoItemRelacion.objects.get(item_origen=it).item_destino
    DocumentoItemService.delete_item(admin, item_dest.id)

    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("0")
    assert it.cantidad_pendiente == Decimal("100")
    assert it.estado_procesamiento == EstadoProcesamientoItemChoices.PENDIENTE
    assert not DocumentoItemRelacion.objects.filter(item_origen=it).exists()


def test_anular_destino_libera_cantidades(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 100)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 25)

    DocumentoService.anular_documento(admin, fv.id)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("0")
    assert it.estado_procesamiento == EstadoProcesamientoItemChoices.PENDIENTE


def test_eliminar_documento_destino_libera(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 100)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 15)

    DocumentoService.delete_documento(admin, fv.id)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("0")
    assert it.cantidad_pendiente == Decimal("100")


def test_no_modificar_producto_item_generado(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 10)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 10)
    item_dest = DocumentoItemRelacion.objects.get(item_origen=it).item_destino

    otro_prod = ProductoFactory(activo=True, maneja_existencias=False)
    with pytest.raises(DocumentoGeneracionItemBloqueadoError):
        DocumentoGeneracionService.validar_item_destino_no_modificar_producto_cantidad(
            item_dest, {"producto": otro_prod.id}
        )

    DocumentoGeneracionService.validar_item_destino_no_modificar_producto_cantidad(
        item_dest, {"cantidad": Decimal("99")}
    )


def test_modal_nc_dos_notas_descuenta_pendiente(admin, ctx):
    """
    NC desde modal: segunda nota no puede superar cantidad pendiente del origen.
    """
    tipo_ncv = _tipo(TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA, "NCV")
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    it = _item(fv, ctx["producto"], ctx["bodega_origen"], 10)

    nc1 = _doc(tipo_ncv, ctx["tercero"], factura_origen=fv)
    item_nc1 = DocumentoItemFactory(
        documento=nc1,
        producto=ctx["producto"],
        bodega=ctx["bodega_origen"],
        cantidad=Decimal("5"),
        precio_unitario=Decimal("1000"),
        costo_unitario=Decimal("500"),
        descuento_porcentaje=Decimal("0"),
        item_origen=it,
    )
    DocumentoGeneracionService.registrar_item_destino_desde_origen_modal(nc1, item_nc1)

    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("5")
    assert it.cantidad_pendiente == Decimal("5")
    assert DocumentoItemRelacion.objects.filter(item_origen=it).count() == 1

    nc2 = _doc(tipo_ncv, ctx["tercero"], factura_origen=fv)
    item_nc2 = DocumentoItemFactory(
        documento=nc2,
        producto=ctx["producto"],
        bodega=ctx["bodega_origen"],
        cantidad=Decimal("7"),
        precio_unitario=Decimal("1000"),
        costo_unitario=Decimal("500"),
        descuento_porcentaje=Decimal("0"),
        item_origen=it,
    )
    with pytest.raises(DocumentoGeneracionCantidadInvalidaError):
        DocumentoGeneracionService.registrar_item_destino_desde_origen_modal(
            nc2, item_nc2
        )

    item_nc2.cantidad = Decimal("5")
    item_nc2.save(update_fields=["cantidad"])
    DocumentoGeneracionService.registrar_item_destino_desde_origen_modal(nc2, item_nc2)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("10")
    assert it.cantidad_pendiente == Decimal("0")


def test_reconciliar_relaciones_huerfanas_modal_nc(admin, ctx):
    """
    Datos legacy sin DocumentoItemRelacion se reparan al listar ítems del origen.
    """
    tipo_ncv = _tipo(TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA, "NCV")
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    it = _item(fv, ctx["producto"], ctx["bodega_origen"], 10)

    nc1 = _doc(tipo_ncv, ctx["tercero"], factura_origen=fv)
    DocumentoItemFactory(
        documento=nc1,
        producto=ctx["producto"],
        bodega=ctx["bodega_origen"],
        cantidad=Decimal("5"),
        precio_unitario=Decimal("1000"),
        costo_unitario=Decimal("500"),
        descuento_porcentaje=Decimal("0"),
        item_origen=it,
    )
    assert DocumentoItemRelacion.objects.filter(item_origen=it).count() == 0

    DocumentoGeneracionService.reconciliar_relaciones_huerfanas_documento_origen(fv.id)
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("5")
    assert it.cantidad_pendiente == Decimal("5")
    assert DocumentoItemRelacion.objects.filter(item_origen=it).count() == 1


def test_endpoint_generar_http(api_client, admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 12)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])

    api_client.force_authenticate(admin)
    resp = api_client.post(
        f"{URL}generar/",
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": False,
            "documento_destino_id": fv.id,
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": "5"}],
        },
        format="json",
    )
    assert resp.status_code == 201, resp.data
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("5")


def test_endpoint_items_pendientes(api_client, admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    _item(cot, ctx["producto"], ctx["bodega_origen"], 8)
    api_client.force_authenticate(admin)
    resp = api_client.get(f"{URL}items-pendientes/", {"documento_origen_id": cot.id})
    assert resp.status_code == 200
    assert len(resp.data["data"]["items"]) == 1
    item = resp.data["data"]["items"][0]
    assert item["cantidad_pendiente"] == "8.000000"
    assert "producto_foto_url" in item


def test_generar_crear_nuevo_documento(admin, ctx):
    """
    Camino crear_nuevo=True vía DocumentoService.crear_documento.
    """
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=ctx["tipo_fv"],
        bodega=ctx["bodega_destino"],
        consecutivo=1,
    )
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 40)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("15")}],
        },
    )
    assert result["data"]["creado_nuevo"] is True
    dest_id = result["data"]["documento_destino"]["id"]
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("15")
    assert DocumentoItem.objects.filter(documento_id=dest_id).count() == 1
    assert DocumentoItemRelacion.objects.filter(item_origen=it).count() == 1


def test_no_borrar_origen_con_relaciones(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 20)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 10)

    with pytest.raises(DocumentoGeneracionOrigenConRelacionesError):
        DocumentoItemService.delete_item(admin, it.id)
    with pytest.raises(DocumentoGeneracionOrigenConRelacionesError):
        DocumentoService.delete_documento(admin, cot.id)
    with pytest.raises(DocumentoGeneracionOrigenConRelacionesError):
        DocumentoService.anular_documento(admin, cot.id)


def _serializer_update_cantidad(item, cantidad):
    return DocumentoItemSerializer(
        item,
        data={
            "documento": item.documento_id,
            "numero_item": item.numero_item,
            "bodega": item.bodega_id,
            "producto": item.producto_id,
            "cantidad": cantidad,
            "precio_unitario": item.precio_unitario,
        },
        partial=True,
    )


def test_cambiar_cantidad_origen_recalcula_pendiente(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 100)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])
    _generar_parcial(admin, cot, fv, it, ctx["bodega_destino"], 30)
    it.refresh_from_db()

    DocumentoItemService.update_item(
        admin, it.id, _serializer_update_cantidad(it, "80")
    )
    it.refresh_from_db()
    assert it.cantidad_procesada == Decimal("30")
    assert it.cantidad_pendiente == Decimal("50")

    with pytest.raises(DocumentoGeneracionCantidadInvalidaError):
        DocumentoItemService.update_item(
            admin, it.id, _serializer_update_cantidad(it, "20")
        )
    it.refresh_from_db()
    assert it.cantidad == Decimal("80")


def test_items_duplicados_en_payload_falla(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 20)
    with pytest.raises(DocumentoGeneracionDatosInvalidosError):
        DocumentoGeneracionService.generar(
            admin,
            {
                "documento_origen_id": cot.id,
                "bodega_id": ctx["bodega_destino"].id,
                "crear_nuevo": True,
                "tipo_documento_destino_id": ctx["tipo_fv"].id,
                "prefijo": "FV",
                "fecha": "2024-06-15",
                "items": [
                    {"item_origen_id": it.id, "cantidad_a_procesar": "5"},
                    {"item_origen_id": it.id, "cantidad_a_procesar": "3"},
                ],
            },
        )


def test_buscar_incluye_paginacion(api_client, admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    _item(cot, ctx["producto"], ctx["bodega_origen"], 3)
    api_client.force_authenticate(admin)
    resp = api_client.post(
        f"{URL}buscar/",
        {
            "clase_destino": 1,
            "clase_origen": 15,
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
            "page": 1,
            "page_size": 10,
        },
        format="json",
    )
    assert resp.status_code == 200
    assert "pagination" in resp.data
    assert resp.data["pagination"]["page"] == 1
    assert resp.data["pagination"]["total"] >= 1
    assert "has_more" in resp.data["pagination"]


def test_buscar_no_filtra_por_tercero_del_destino(api_client, admin, ctx):
    """
    documento_destino_id no debe imponer el tercero del destino.
    """
    otro = TerceroFactory(identificacion="800999888")
    cot_otro = _doc(ctx["tipo_cot"], otro, numero_documento=50)
    _item(cot_otro, ctx["producto"], ctx["bodega_origen"], 4)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])

    api_client.force_authenticate(admin)
    resp = api_client.post(
        f"{URL}buscar/",
        {
            "clase_destino": 1,
            "clase_origen": 15,
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
            "documento_destino_id": fv.id,
        },
        format="json",
    )
    assert resp.status_code == 200
    ids = {d["id"] for d in resp.data["data"]}
    assert cot_otro.id in ids


def test_buscar_con_tercero_incluye_origen_sin_tercero(api_client, admin, ctx):
    cot_sin = _doc(ctx["tipo_cot"], None, numero_documento=51)
    _item(cot_sin, ctx["producto"], ctx["bodega_origen"], 2)

    api_client.force_authenticate(admin)
    resp = api_client.post(
        f"{URL}buscar/",
        {
            "clase_destino": 1,
            "clase_origen": 15,
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
            "tercero_id": ctx["tercero"].id,
        },
        format="json",
    )
    assert resp.status_code == 200
    ids = {d["id"] for d in resp.data["data"]}
    assert cot_sin.id in ids


def test_buscar_separa_nit_y_nombre_tercero(api_client, admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    _item(cot, ctx["producto"], ctx["bodega_origen"], 1)
    api_client.force_authenticate(admin)
    resp = api_client.post(
        f"{URL}buscar/",
        {
            "clase_destino": 1,
            "clase_origen": 15,
            "fecha_inicial": "2024-06-01",
            "fecha_final": "2024-06-30",
        },
        format="json",
    )
    assert resp.status_code == 200
    row = next(d for d in resp.data["data"] if d["id"] == cot.id)
    assert row["tercero_identificacion"] == ctx["tercero"].identificacion
    assert row["tercero_nombre"]
    assert ctx["tercero"].identificacion not in (row["tercero_nombre"] or "")


def test_generar_copia_descuento_valor_y_observacion_origen(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"], observaciones="Obs cotización")
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 10)
    it.descuento_porcentaje = Decimal("5")
    it.descuento_valor = Decimal("500")  # total ya calculado en origen
    it.save(update_fields=["descuento_porcentaje", "descuento_valor"])
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])

    DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": False,
            "documento_destino_id": fv.id,
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("10")}],
        },
    )
    item_dest = DocumentoItem.objects.get(documento_id=fv.id)
    assert item_dest.descuento_porcentaje == Decimal("0")
    assert item_dest.descuento_valor == Decimal("500.00")
    fv.refresh_from_db()
    assert (
        "factura generada a partir de la cotización" in (fv.observaciones or "").lower()
    )


def test_generar_copia_solo_descuento_valor(admin, ctx):
    cot = _doc(ctx["tipo_cot"], ctx["tercero"])
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 4)
    it.descuento_porcentaje = Decimal("0")
    it.descuento_valor = Decimal("250")
    it.save(update_fields=["descuento_porcentaje", "descuento_valor"])
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])

    DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": False,
            "documento_destino_id": fv.id,
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("4")}],
        },
    )
    item_dest = DocumentoItem.objects.get(documento_id=fv.id)
    assert item_dest.descuento_porcentaje == Decimal("0")
    assert item_dest.descuento_valor == Decimal("250.00")


def test_generar_nuevo_agrega_observacion_documento_origen(admin, ctx):
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=ctx["tipo_fv"],
        bodega=ctx["bodega_destino"],
        consecutivo=1,
    )
    cot = _doc(ctx["tipo_cot"], ctx["tercero"], numero_documento=7)
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 5)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("5")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    obs = (dest.observaciones or "").lower()
    assert "factura generada a partir de la cotización" in obs
    assert "7" in obs


def test_generar_crear_nuevo_tercero_distinto_usa_origen(admin, ctx):
    """
    Documento nuevo debe tomar tercero del pedido, no el predeterminado del tipo.
    """
    from ewoa.inventory.models.tipo_documento import TipoDocumentoValorPredeterminado

    otro = TerceroFactory(identificacion="800999888")
    TipoDocumentoValorPredeterminado.objects.create(
        tipo_documento=ctx["tipo_fv"],
        tercero=ctx["tercero"],
    )
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=ctx["tipo_fv"],
        bodega=ctx["bodega_destino"],
        consecutivo=1,
    )
    ped = _doc(ctx["tipo_ped"], otro, numero_documento=21)
    it = _item(ped, ctx["producto"], ctx["bodega_origen"], 4)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": ped.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("4")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    assert dest.tercero_id == otro.id


def test_generar_precio_desde_tot_base_si_precio_unitario_cero(admin, ctx):
    """
    Pedido con precio en tot_base pero precio_unitario=0 debe generar factura.
    """
    from unittest.mock import patch

    from ewoa.inventory.services.documento_generacion_service import (
        DocumentoGeneracionService,
    )

    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=ctx["tipo_fv"],
        bodega=ctx["bodega_destino"],
        consecutivo=1,
    )
    ped = _doc(ctx["tipo_ped"], ctx["tercero"], numero_documento=22)
    it = _item(ped, ctx["producto"], ctx["bodega_origen"], 10)
    it.precio_unitario = Decimal("0")
    it.tot_base = Decimal("10000")
    it.save(update_fields=["precio_unitario", "tot_base"])

    with patch.object(
        DocumentoGeneracionService,
        "recalcular_procesamiento_item",
        side_effect=lambda item: item,
    ), patch.object(
        DocumentoGeneracionService,
        "_precios_linea_destino",
        return_value=(Decimal("1000"), Decimal("0")),
    ):
        result = DocumentoGeneracionService.generar(
            admin,
            {
                "documento_origen_id": ped.id,
                "bodega_id": ctx["bodega_destino"].id,
                "crear_nuevo": True,
                "tipo_documento_destino_id": ctx["tipo_fv"].id,
                "prefijo": ctx["bodega_destino"].prefijo,
                "fecha": "2024-06-15",
                "items": [
                    {"item_origen_id": it.id, "cantidad_a_procesar": Decimal("10")}
                ],
            },
        )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    item_dest = DocumentoItem.objects.get(documento_id=dest.id)
    assert item_dest.precio_unitario == Decimal("1000")


def test_generar_copia_descuento_desde_tot_descuento(admin, ctx):
    """
    Cotización con tot_descuento y precio en tot_base conserva descuento en FV.
    """
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=ctx["tipo_fv"],
        bodega=ctx["bodega_destino"],
        consecutivo=1,
    )
    cot = _doc(ctx["tipo_cot"], ctx["tercero"], numero_documento=31)
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 10)
    it.precio_unitario = Decimal("0")
    it.tot_base = Decimal("9000")
    it.tot_descuento = Decimal("1000")
    it.descuento_porcentaje = Decimal("0")
    it.descuento_valor = Decimal("0")
    it.save(
        update_fields=[
            "precio_unitario",
            "tot_base",
            "tot_descuento",
            "descuento_porcentaje",
            "descuento_valor",
        ]
    )

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("10")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    item_dest = DocumentoItem.objects.get(documento_id=dest.id)
    assert item_dest.precio_unitario == Decimal("1000")
    assert item_dest.tot_descuento == Decimal("1000.00")


def test_generar_oc_a_fc_con_documento_externo_requerido(admin, ctx):
    """
    OC sin documento_externo + FC que lo exige → se sintetiza referencia.
    """
    ctx["tipo_fc"].cab_req_documento_externo = (
        TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
    )
    ctx["tipo_fc"].save(update_fields=["cab_req_documento_externo"])
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=ctx["tipo_fc"],
        bodega=ctx["bodega_destino"],
        consecutivo=1,
    )
    oc = _doc(ctx["tipo_oc"], ctx["tercero"], numero_documento=12, prefijo="OC")
    it = DocumentoItemFactory(
        documento=oc,
        producto=ctx["producto"],
        bodega=ctx["bodega_origen"],
        cantidad=Decimal("3"),
        precio_unitario=Decimal("2000"),
        costo_unitario=Decimal("0"),
        descuento_porcentaje=Decimal("0"),
    )

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": oc.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fc"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("3")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    assert dest.documento_externo
    item_dest = DocumentoItem.objects.get(documento_id=dest.id)
    assert item_dest.costo_unitario > 0


def test_generar_origen_sin_tercero_usa_destino(admin, ctx):
    ped = _doc(ctx["tipo_ped"], None, numero_documento=88)
    it = _item(ped, ctx["producto"], ctx["bodega_origen"], 6)
    fv = _doc(ctx["tipo_fv"], ctx["tercero"])

    DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": ped.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": False,
            "documento_destino_id": fv.id,
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("6")}],
        },
    )
    assert DocumentoItem.objects.filter(documento_id=fv.id).count() == 1


def test_generar_origen_sin_tercero_crear_nuevo_usa_tercero_destino(admin, ctx):
    TipoDocumentoConsecutivo.objects.create(
        tipo_documento=ctx["tipo_fv"],
        bodega=ctx["bodega_destino"],
        consecutivo=1,
    )
    ped = _doc(ctx["tipo_ped"], None, numero_documento=89)
    it = _item(ped, ctx["producto"], ctx["bodega_origen"], 3)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": ped.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "tercero_destino_id": ctx["tercero"].id,
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("3")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    assert dest.tercero_id == ctx["tercero"].id


def test_generar_oc_a_fc_agregar_al_actual_completa_documento_externo(admin, ctx):
    ctx["tipo_fc"].cab_req_documento_externo = (
        TipoDocumentoConstants.CAB_REQ_SI_REQUERIDO
    )
    ctx["tipo_fc"].save(update_fields=["cab_req_documento_externo"])
    oc = _doc(ctx["tipo_oc"], ctx["tercero"], numero_documento=15, prefijo="OC")
    oc.documento_externo = None
    oc.save(update_fields=["documento_externo"])
    it = _item(oc, ctx["producto"], ctx["bodega_origen"], 2)
    fc = _doc(ctx["tipo_fc"], ctx["tercero"])
    fc.documento_externo = None
    fc.save(update_fields=["documento_externo"])

    DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": oc.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": False,
            "documento_destino_id": fc.id,
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("2")}],
        },
    )
    fc.refresh_from_db()
    assert fc.documento_externo == "OC-15"


def test_buscar_incluye_origen_sin_tercero(admin, ctx):
    ped = _doc(ctx["tipo_ped"], None, numero_documento=90)
    _item(ped, ctx["producto"], ctx["bodega_origen"], 5)

    result = DocumentoGeneracionService.buscar_documentos_origen(
        admin,
        clase_destino=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        clase_origen=TipoDocumentoConstants.CLASE_PEDIDO_VENTA,
        fecha_inicial=date(2024, 1, 1),
        fecha_final=date(2024, 12, 31),
    )
    ids = [row["id"] for row in result["data"]]
    assert ped.id in ids


def test_buscar_fechas_invalidas_mensaje_completo(api_client, admin, ctx):
    api_client.force_authenticate(admin)
    resp = api_client.post(
        f"{URL}buscar/",
        {
            "clase_destino": 1,
            "clase_origen": 15,
            "fecha_inicial": "2024-06-30",
            "fecha_final": "2024-06-01",
        },
        format="json",
    )
    assert resp.status_code == 400
    body = str(resp.data).lower()
    assert "fecha inicial no puede ser mayor" in body
    assert "fecha final no puede ser menor" in body


# ---------------------------------------------------------------------------
# Flujo push: crear_nuevo por clase origen + overrides de cabecera
# ---------------------------------------------------------------------------


def _consecutivo(tipo, bodega):
    return TipoDocumentoConsecutivo.objects.create(
        tipo_documento=tipo, bodega=bodega, consecutivo=1
    )


@pytest.mark.parametrize("clase_key", ["tipo_cot", "tipo_ped", "tipo_rem"])
def test_push_crear_nuevo_salida_a_factura_venta(admin, ctx, clase_key):
    """
    Push desde cotización/pedido/remisión crea Factura Venta nueva.
    """
    _consecutivo(ctx["tipo_fv"], ctx["bodega_destino"])
    origen = _doc(ctx[clase_key], ctx["tercero"], numero_documento=11)
    it = _item(origen, ctx["producto"], ctx["bodega_origen"], 5)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": origen.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("5")}],
        },
    )
    assert result["data"]["creado_nuevo"] is True
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    assert dest.tipo_de_documento.clase_documento == (
        TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )
    assert DocumentoItem.objects.filter(documento_id=dest.id).count() == 1


def test_push_crear_nuevo_orden_compra_a_factura_compra(admin, ctx):
    """
    Push desde orden de compra (entrada) crea Factura Compra nueva.
    """
    _consecutivo(ctx["tipo_fc"], ctx["bodega_destino"])
    oc = _doc(ctx["tipo_oc"], ctx["tercero"], numero_documento=33, prefijo="OC")
    it = _item(oc, ctx["producto"], ctx["bodega_origen"], 4)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": oc.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fc"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("4")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    assert dest.tipo_de_documento.clase_documento == (
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA
    )


def test_push_conversion_invalida_salida_a_compra(admin, ctx):
    """
    Cotización (salida) no puede generar Factura Compra (entrada).
    """
    _consecutivo(ctx["tipo_fc"], ctx["bodega_destino"])
    cot = _doc(ctx["tipo_cot"], ctx["tercero"], numero_documento=44)
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 2)

    with pytest.raises(DocumentoGeneracionConversionInvalidaError):
        DocumentoGeneracionService.generar(
            admin,
            {
                "documento_origen_id": cot.id,
                "bodega_id": ctx["bodega_destino"].id,
                "crear_nuevo": True,
                "tipo_documento_destino_id": ctx["tipo_fc"].id,
                "prefijo": ctx["bodega_destino"].prefijo,
                "fecha": "2024-06-15",
                "items": [
                    {"item_origen_id": it.id, "cantidad_a_procesar": Decimal("2")}
                ],
            },
        )


def test_push_override_observaciones_reemplaza_auto(admin, ctx):
    """
    Observación editada por el usuario reemplaza la auto-generada.
    """
    _consecutivo(ctx["tipo_fv"], ctx["bodega_destino"])
    cot = _doc(ctx["tipo_cot"], ctx["tercero"], numero_documento=55)
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 3)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "observaciones": "Observación editada por el usuario",
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("3")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    assert dest.observaciones == "Observación editada por el usuario"


def test_push_override_forma_de_pago(admin, ctx):
    """
    La forma de pago editada por el usuario prima sobre la del origen.
    """
    _consecutivo(ctx["tipo_fv"], ctx["bodega_destino"])
    fp_override = FormaDePagoFactory()
    cot = _doc(ctx["tipo_cot"], ctx["tercero"], numero_documento=66)
    it = _item(cot, ctx["producto"], ctx["bodega_origen"], 2)

    result = DocumentoGeneracionService.generar(
        admin,
        {
            "documento_origen_id": cot.id,
            "bodega_id": ctx["bodega_destino"].id,
            "crear_nuevo": True,
            "tipo_documento_destino_id": ctx["tipo_fv"].id,
            "prefijo": ctx["bodega_destino"].prefijo,
            "fecha": "2024-06-15",
            "forma_de_pago_destino_id": fp_override.id,
            "items": [{"item_origen_id": it.id, "cantidad_a_procesar": Decimal("2")}],
        },
    )
    dest = Documento.objects.get(id=result["data"]["documento_destino"]["id"])
    assert dest.forma_de_pago_id == fp_override.id
