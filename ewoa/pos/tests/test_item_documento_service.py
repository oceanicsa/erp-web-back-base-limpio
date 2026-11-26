"""
Pruebas unitarias para POST /api/pos/item-documento (PosItemDocumentoService).

Casos alineados con la especificación:
- Primer ítem: crea documento (mesa, tipo_documento, producto, cantidad, precio, observación opcional).
- Ítem con documento existente: agrega al documento indicado.
- Mesa con documento abierto y compartir_mesa=false → DOCINV_006.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.errors.errores_documento import (
    DocumentoCreateError,
    DocumentoInvalidDataError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemRequiredFieldError
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoAuditoria,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    NaturalezaChoices,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaDatoInvalidoError,
    PosSeccionMesaInactivaError,
    PosSeccionMesaNotFoundError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory
from ewoa.users.tests.factories import UserFactory


def _user_with_full_document_permissions():
    """Usuario con permisos para crear documento e ítems (mismo criterio que tests de inventario)."""
    user = UserFactory()
    user.is_superuser = True
    user.save()
    return user


def _periodo_abierto_hoy():
    hoy = date.today()
    periodo, _ = Periodo.objects.get_or_create(
        anio=hoy.year,
        mes=hoy.month,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    if periodo.estado != EstadoPeriodoChoices.ABIERTO:
        periodo.estado = EstadoPeriodoChoices.ABIERTO
        periodo.save(update_fields=["estado"])
    return periodo


def _tipo_documento_venta_pos():
    """Tipo clase Factura Venta (código puede ser FEP u otro sin la palabra venta)."""
    from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
    from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices

    suffix = uuid.uuid4().hex[:6]
    return TipoDocumentoFactory(
        codigo=(f"FEP{suffix}")[:20],
        descripcion=f"Venta POS {suffix}",
        naturaleza=NaturalezaChoices.SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        es_documento_electronico=False,
        activo=True,
        cab_req_forma_pago=0,
        cab_req_tercero=0,
        cab_req_dir_despacho=0,
        cab_req_patron_contable=0,
        cab_req_documento_externo=0,
        cab_req_vendedor=0,
        cab_req_inc_bolsa=0,
        cab_req_flete=0,
        cab_req_orden_de_compra=0,
        cab_req_contrato=0,
        cab_req_observacion=0,
        cab_req_operador_crediticio=0,
        det_req_descuento_porcentaje=CabReqTipoDocumentoChoices.SI_OPCIONAL,
        det_req_descuento_dinero=CabReqTipoDocumentoChoices.SI_OPCIONAL,
    )


def _setup_bodega_mesa_producto_tipo():
    """Período abierto, bodega con prefijo, tipo venta POS, consecutivo y mesa activa."""
    _periodo_abierto_hoy()
    prefijo = f"P{uuid.uuid4().hex[:3]}".upper()[:5]
    bodega = BodegaFactory(prefijo=prefijo, activo=True)
    PosControlDiario.objects.get_or_create(
        fecha=date.today(),
        bodega=bodega,
        defaults={
            "esta_aperturado": True,
            "base_inicial": Decimal("0"),
        },
    )
    tipo_doc = _tipo_documento_venta_pos()
    TipoDocumentoConsecutivo.objects.update_or_create(
        tipo_documento=tipo_doc,
        bodega=bodega,
        defaults={"consecutivo": 0},
    )
    seccion = PosSeccionBodegaFactory(bodega=bodega, activo=True)
    mesa = PosSeccionMesaFactory(seccion_bodega=seccion, activo=True)
    producto = ProductoFactory(activo=True)
    return bodega, tipo_doc, mesa, producto


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosItemDocumentoService:
    """Pruebas de PosItemDocumentoService.create_item_documento."""

    def test_primer_item_sin_documento_crea_documento_y_item(self):
        """Primer ítem: sin documento, crea documento con marcador de mesa y agrega el ítem."""
        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()

        payload = {
            "mesa": mesa.id,
            "tipo_documento": tipo_doc.id,
            "producto": producto.id,
            "cantidad": "2",
            "precio": "15000",
            "observacion": "Sin cebolla",
        }

        result = PosItemDocumentoService.create_item_documento(user, payload)

        assert result["message"] == "Documento creado exitosamente"
        doc_id = result["data"]["id"]
        documento = Documento.objects.get(id=doc_id)
        assert documento.estado_edicion == EstadoEdicionChoices.EN_EDICION
        assert not documento.anulado
        assert f"[POS_MESA:{mesa.id}]" in (documento.observaciones or "")
        items = result["data"].get("items") or []
        assert len(items) >= 1
        assert items[0]["producto"]["value"] == producto.id
        assert Decimal(str(items[0]["cantidad"])) == Decimal("2")

    def test_pos_crea_documento_sin_documento_externo_aunque_tipo_lo_exija(self):
        """POS no captura documento externo; no debe fallar al cambiar tipo en caja."""
        from ewoa.common.tests.factories import TerceroFactory
        from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices

        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()
        tipo_doc.cab_req_documento_externo = CabReqTipoDocumentoChoices.SI_REQUERIDO
        tipo_doc.save(update_fields=["cab_req_documento_externo"])
        tercero = TerceroFactory(activo=True)

        result = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "tercero": tercero.id,
                "cantidad": "1",
                "precio": "13000",
            },
        )

        assert result["message"] == "Documento creado exitosamente"
        documento = Documento.objects.get(id=result["data"]["id"])
        assert not documento.documento_externo

    def test_primer_item_compartir_mesa_true_crea_nuevo_aunque_haya_abierto(self):
        """Con documento abierto en la mesa, compartir_mesa=true permite crear otro documento."""
        user = _user_with_full_document_permissions()
        bodega, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()

        first = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "1000",
            },
        )
        id_first = first["data"]["id"]

        second = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "2000",
                "compartir_mesa": True,
            },
        )
        id_second = second["data"]["id"]
        assert id_second != id_first
        assert f"[POS_MESA:{mesa.id}]" in (
            Documento.objects.get(id=id_second).observaciones or ""
        )

    def test_mesa_con_documento_abierto_sin_compartir_mesa_agrega_al_documento_existente(
        self,
    ):
        """Con documento abierto en mesa y compartir_mesa=false, se agrega al documento actual."""
        user = _user_with_full_document_permissions()
        bodega, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()

        first = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "5000",
            },
        )
        id_first = first["data"]["id"]

        second = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "5000",
                "compartir_mesa": False,
            },
        )
        assert second["data"]["id"] == id_first

    def test_offline_order_key_reintento_devuelve_mismo_documento_sin_duplicar_item(
        self,
    ):
        """Reintento del primer POST offline con la misma clave devuelve el documento ya creado."""
        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()
        offline_order_key = f"offline-{uuid.uuid4().hex[:8]}"

        first = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "5000",
                "offline_order_key": offline_order_key,
            },
        )
        first_doc_id = first["data"]["id"]

        second = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "5000",
                "offline_order_key": offline_order_key,
            },
        )

        documento = Documento.objects.get(id=first_doc_id)
        assert second["data"]["id"] == first_doc_id
        assert second["message"] == "Documento offline recuperado correctamente"
        assert documento.documentos_items.count() == 1
        assert f"[POS_OFFLINE_ORDER:{offline_order_key}]" in (
            documento.observaciones or ""
        )

    def test_offline_order_key_distinto_en_misma_mesa_lanza_conflicto(self):
        """Si otro terminal sincroniza la misma mesa con otra clave offline, no se fusiona."""
        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()

        PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "5000",
                "offline_order_key": f"offline-a-{uuid.uuid4().hex[:8]}",
            },
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "mesa": mesa.id,
                    "tipo_documento": tipo_doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    "precio": "5000",
                    "offline_order_key": f"offline-b-{uuid.uuid4().hex[:8]}",
                },
            )

        detail = exc.value.detail
        assert detail["errors"][0]["code"] == "POS_OFFLINE_MESA_CONFLICT"
        assert str(detail["mesa_id"]) == str(mesa.id)

    def test_agregar_item_a_documento_existente(self):
        """Con documento en el payload se agrega ítem al documento existente (sin validar mesa ocupada)."""
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()

        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date.today(),
        )
        producto_2 = ProductoFactory(activo=True)

        result = PosItemDocumentoService.create_item_documento(
            user,
            {
                "documento": doc.id,
                "bodega": bodega.id,
                "producto": producto_2.id,
                "cantidad": 3,
                "precio": "9000",
                "observacion": "Extra",
            },
        )

        assert result["message"] == "Producto adicionado al documento correctamente"
        assert result["data"]["id"] == doc.id
        items = result["data"].get("items") or []
        product_ids = {it["producto"]["value"] for it in items}
        assert producto_2.id in product_ids

    def test_primer_item_falta_campo_requerido(self):
        """Sin documento, si falta un campo obligatorio → DocumentoItemRequiredFieldError."""
        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()

        with pytest.raises(DocumentoItemRequiredFieldError) as exc:
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "mesa": mesa.id,
                    "tipo_documento": tipo_doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    # falta precio
                },
            )
        assert exc.value.detail["errors"][0]["field"] == "precio"

    def test_mesa_no_existe_o_inactiva(self):
        """Mesa inexistente o inactiva → PosSeccionMesaNotFoundError."""
        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()

        with pytest.raises(PosSeccionMesaNotFoundError):
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "mesa": 999_999_999,
                    "tipo_documento": tipo_doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    "precio": "1",
                },
            )

        mesa_inactiva = PosSeccionMesaFactory(
            seccion_bodega=mesa.seccion_bodega, activo=False
        )
        with pytest.raises(PosSeccionMesaInactivaError) as exc:
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "mesa": mesa_inactiva.id,
                    "tipo_documento": tipo_doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    "precio": "1",
                },
            )
        assert exc.value.detail["errors"][0]["code"] == "MESSEC_008"

    def test_mesa_id_invalido(self):
        """Mesa no numérica o <= 0 → PosSeccionMesaDatoInvalidoError."""
        user = _user_with_full_document_permissions()
        _, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()

        with pytest.raises(PosSeccionMesaDatoInvalidoError):
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "mesa": 0,
                    "tipo_documento": tipo_doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    "precio": "1",
                },
            )

    def test_bodega_sin_prefijo_no_crea_documento(self):
        """Si la bodega de la mesa no tiene prefijo, no se puede crear el documento."""
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega = BodegaFactory(prefijo="X1234", activo=True)
        bodega.prefijo = ""
        bodega.save(update_fields=["prefijo"])

        tipo_doc = _tipo_documento_venta_pos()
        TipoDocumentoConsecutivo.objects.update_or_create(
            tipo_documento=tipo_doc,
            bodega=bodega,
            defaults={"consecutivo": 0},
        )
        seccion = PosSeccionBodegaFactory(bodega=bodega, activo=True)
        mesa = PosSeccionMesaFactory(seccion_bodega=seccion, activo=True)
        producto = ProductoFactory(activo=True)

        with pytest.raises(DocumentoCreateError) as exc:
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "mesa": mesa.id,
                    "tipo_documento": tipo_doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    "precio": "1",
                },
            )
        assert "prefijo" in str(exc.value.detail).lower()

    def test_modificar_item_documento_pagado_docinv_012(self):
        """Cuando el documento del item está pagado, retorna DOCINV_012."""
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=1,
            precio_unitario=Decimal("1000"),
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosItemDocumentoService.update_item_documento(
                user,
                item.id,
                {"cantidad": "2"},
            )

        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_create_con_mesa_y_documento_docinv_006(self):
        user = _user_with_full_document_permissions()
        bodega, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=date.today(),
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "mesa": mesa.id,
                    "documento": doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    "precio": "1000",
                },
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_006"

    def test_create_con_documento_pagado_docinv_012(self):
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date.today(),
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosItemDocumentoService.create_item_documento(
                user,
                {
                    "documento": doc.id,
                    "producto": producto.id,
                    "cantidad": "1",
                    "precio": "1000",
                },
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_eliminar_item_documento_pagado_docinv_012(self):
        """Cuando el documento del item está pagado, eliminar retorna DOCINV_012."""
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=1,
            precio_unitario=Decimal("1000"),
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosItemDocumentoService.delete_item_documento(
                user,
                item.id,
                "prueba",
            )

        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_eliminar_item_sin_motivo_registra_auditoria_motivo_por_defecto(self):
        """DELETE sin motivo guarda '(No se registró motivo)' y datos del ítem en auditoría."""
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=2,
            precio_unitario=Decimal("5000"),
            observaciones="nota item",
        )
        doc_pk = doc.pk

        PosItemDocumentoService.delete_item_documento(user, item.id, None)

        audit = DocumentoAuditoria.objects.get(
            documento_id=doc_pk,
            accion=DocumentoAuditoria.ACCION_ELIMINAR_ITEM,
        )
        assert audit.motivo == "(No se registró motivo)"
        assert audit.datos_anteriores["cantidad"] == "2.000000"
        assert Decimal(audit.datos_anteriores["precio_unitario"]) == Decimal("5000")
        assert audit.datos_anteriores["observaciones"] == "nota item"
        assert audit.datos_nuevos == {}

    def test_eliminar_item_con_motivo_registra_auditoria(self):
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=1,
            precio_unitario=Decimal("3000"),
        )

        PosItemDocumentoService.delete_item_documento(
            user, item.id, "  Cliente canceló  "
        )

        audit = DocumentoAuditoria.objects.get(
            documento_id=doc.pk,
            accion=DocumentoAuditoria.ACCION_ELIMINAR_ITEM,
        )
        assert audit.motivo == "Cliente canceló"

    def test_modificar_item_registra_auditoria_valores_anterior_y_nuevo(self):
        user = _user_with_full_document_permissions()
        _periodo_abierto_hoy()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=1,
            precio_unitario=Decimal("1000"),
            descuento_porcentaje=Decimal("0"),
            descuento_valor=Decimal("0"),
            observaciones="antes",
        )

        PosItemDocumentoService.update_item_documento(
            user,
            item.id,
            {"cantidad": "3", "observacion": "después"},
        )

        audit = DocumentoAuditoria.objects.get(
            documento_id=doc.pk,
            documento_item_id=item.id,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_ITEM,
        )
        assert audit.datos_anteriores["cantidad"] == "1.000000"
        assert audit.datos_nuevos["cantidad"] == "3.000000"
        assert audit.datos_anteriores["observaciones"] == "antes"
        assert audit.datos_nuevos["observaciones"] == "después"

    def test_create_item_con_descuento_valor(self):
        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa, producto = _setup_bodega_mesa_producto_tipo()

        result = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "2",
                "precio": "10000",
                "descuento_valor": "1500",
            },
        )

        item = result["data"]["items"][0]
        assert Decimal(str(item["descuento_valor"])) == Decimal("1500.00")
        assert Decimal(str(item["tot_descuento"])) == Decimal("1500.00")

    def test_update_item_descuento_valor_recalcula_totales(self):
        user = _user_with_full_document_permissions()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=2,
            precio_unitario=Decimal("10000"),
        )

        result = PosItemDocumentoService.update_item_documento(
            user,
            item.id,
            {"descuento_valor": "2000", "porcentaje_descuento": "0"},
        )

        item_data = result["data"]
        assert Decimal(str(item_data["descuento_valor"])) == Decimal("2000.00")
        assert Decimal(str(item_data["tot_descuento"])) == Decimal("2000.00")

    def test_rechaza_descuento_valor_mayor_subtotal(self):
        user = _user_with_full_document_permissions()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=1,
            precio_unitario=Decimal("1000"),
            descuento_porcentaje=Decimal("0"),
            descuento_valor=Decimal("0"),
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosItemDocumentoService.update_item_documento(
                user,
                item.id,
                {"descuento_valor": "1500"},
            )

        assert exc.value.detail["errors"][0]["code"] == "POS_DSCTO_003"

    def test_rechaza_descuento_porcentaje_y_valor_simultaneos(self):
        user = _user_with_full_document_permissions()
        bodega, tipo_doc, _, producto = _setup_bodega_mesa_producto_tipo()
        doc = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo=bodega.prefijo,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date.today(),
        )
        item = DocumentoItemFactory(
            documento=doc,
            bodega=bodega,
            producto=producto,
            cantidad=1,
            precio_unitario=Decimal("10000"),
            descuento_porcentaje=Decimal("0"),
            descuento_valor=Decimal("0"),
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosItemDocumentoService.update_item_documento(
                user,
                item.id,
                {"porcentaje_descuento": "10", "descuento_valor": "500"},
            )

        assert exc.value.detail["errors"][0]["code"] == "POS_DSCTO_002"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosItemDocumentoTrasMoverMesa:
    """Regresión: tras mover mesa, agregar en la mesa origen no reengancha el doc movido."""

    def test_tras_mover_agregar_en_mesa_origen_crea_documento_nuevo(self):
        from ewoa.pos.services.pos_documento_services import PosDocumentoService

        user = _user_with_full_document_permissions()
        bodega, tipo_doc, mesa_origen, producto = _setup_bodega_mesa_producto_tipo()
        mesa_destino = PosSeccionMesaFactory(
            seccion_bodega=mesa_origen.seccion_bodega, activo=True
        )
        producto2 = ProductoFactory(activo=True)

        first = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa_origen.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "1000",
            },
        )
        doc_movido_id = first["data"]["id"]

        PosDocumentoService.mover_documento_pos(
            user, doc_movido_id, {"mesa_destino": mesa_destino.id}
        )
        doc_movido = Documento.objects.get(id=doc_movido_id)
        assert doc_movido.mesa_id == mesa_destino.id
        assert f"[POS_MESA:{mesa_destino.id}]" in (doc_movido.observaciones or "")

        # Simula reabrir mesa origen (sin documento local) y agregar producto
        second = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa_origen.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto2.id,
                "cantidad": "1",
                "precio": "2000",
            },
        )
        doc_nuevo_id = second["data"]["id"]
        assert doc_nuevo_id != doc_movido_id

        doc_movido.refresh_from_db()
        assert Documento.objects.get(id=doc_nuevo_id).mesa_id == mesa_origen.id
        assert doc_movido.mesa_id == mesa_destino.id
        items_movido = list(
            Documento.objects.get(id=doc_movido_id).documentos_items.values_list(
                "producto_id", flat=True
            )
        )
        assert producto.id in items_movido
        assert producto2.id not in items_movido

    def test_marcador_stale_no_reengancha_documento_movido(self):
        """Aunque observaciones digan [POS_MESA:origen], el lookup solo usa FK mesa."""
        user = _user_with_full_document_permissions()
        _, tipo_doc, mesa_origen, producto = _setup_bodega_mesa_producto_tipo()
        mesa_destino = PosSeccionMesaFactory(
            seccion_bodega=mesa_origen.seccion_bodega, activo=True
        )
        producto2 = ProductoFactory(activo=True)

        first = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa_origen.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto.id,
                "cantidad": "1",
                "precio": "1000",
            },
        )
        doc_id = first["data"]["id"]
        doc = Documento.objects.get(id=doc_id)
        # Simula bug viejo: FK ya en destino, marcador aún en origen
        doc.mesa = mesa_destino
        doc.observaciones = f"[POS_MESA:{mesa_origen.id}]"
        doc.save(update_fields=["mesa", "observaciones", "updated_at"])

        second = PosItemDocumentoService.create_item_documento(
            user,
            {
                "mesa": mesa_origen.id,
                "tipo_documento": tipo_doc.id,
                "producto": producto2.id,
                "cantidad": "1",
                "precio": "2000",
            },
        )
        assert second["data"]["id"] != doc_id
        assert Documento.objects.get(id=doc_id).documentos_items.count() == 1
