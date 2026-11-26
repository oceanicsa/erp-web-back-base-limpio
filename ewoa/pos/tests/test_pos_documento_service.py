"""
Pruebas unitarias para PUT /api/pos/documento/{id} (PosDocumentoService).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import pytest
from django.http import FileResponse

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import (
    PeriodoFactory,
    TerceroFactory,
    VendedoresFactory,
)
from ewoa.inventory.errors.errores_documento import (
    DocumentoInvalidDataError,
    DocumentoNotFoundError,
    DocumentoPagadoError,
    DocumentoPermissionError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoAuditoria,
    DocumentoItem,
    DocumentoPago,
    DocumentoResoluciones,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoElectronicoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ResolucionesFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaEnUsoError,
    PosSeccionMesaError,
    PosSeccionMesaInactivaError,
    PosSeccionMesaNotFoundError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionBodega, PosSeccionMesa
from ewoa.pos.services.pos_documento_services import PosDocumentoService
from ewoa.pos.services.comanda_impresion_incremental_service import (
    ComandaImpresionIncrementalService,
    ItemComandaImpresion,
)
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory
from ewoa.users.models import (
    UsuarioImprimirMarcado,
    UsuarioImprimirMarcadoConfiguracionChoices,
)
from ewoa.users.tests.factories import UserFactory

# pylint: disable=no-member,protected-access


def _user_with_change_documento():
    user = UserFactory()
    user.is_superuser = True
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDocumentoServiceCabecera:  # pylint: disable=too-many-public-methods
    def test_documento_pagado_tercero_genera_docinv_012(self):
        """
        Documento pagado al cambiar tercero → DOCINV_012.
        """
        user = _user_with_change_documento()
        tercero_viejo = TerceroFactory(activo=True)
        tercero_nuevo = TerceroFactory(activo=True)
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            tercero=tercero_viejo,
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.update_documento_cabecera_pos(
                user, documento.id, {"tercero": tercero_nuevo.id}
            )

        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_documento_pagado_vendedor_genera_docinv_012(self):
        """
        Documento pagado al cambiar vendedor → DOCINV_012.
        """
        user = _user_with_change_documento()
        v1 = VendedoresFactory(activo=True)
        v2 = VendedoresFactory(activo=True)
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            vendedor=v1,
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.update_documento_cabecera_pos(
                user, documento.id, {"vendedor": v2.id}
            )

        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_requiere_tercero_o_vendedor(self):
        user = _user_with_change_documento()
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
        )
        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.update_documento_cabecera_pos(user, documento.id, {})
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_004"

    def test_cambio_tercero_registra_auditoria(self):
        user = _user_with_change_documento()
        t1 = TerceroFactory(activo=True)
        t2 = TerceroFactory(activo=True)
        doc_fecha = date(2026, 4, 10)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            tercero=t1,
            fecha=doc_fecha,
        )

        result = PosDocumentoService.update_documento_cabecera_pos(
            user, documento.id, {"tercero": t2.id}
        )

        assert result["message"] == "Documento modificado exitosamente"
        assert result["data"]["tercero"]["value"] == t2.id

        audit = DocumentoAuditoria.objects.get(
            documento_id=documento.id,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
        )
        assert audit.datos_anteriores["tercero_id"] == t1.id
        assert audit.datos_nuevos["tercero_id"] == t2.id

    def test_cambio_vendedor_registra_auditoria(self):
        user = _user_with_change_documento()
        v1 = VendedoresFactory(activo=True)
        v2 = VendedoresFactory(activo=True)
        doc_fecha = date(2026, 3, 10)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            vendedor=v1,
            fecha=doc_fecha,
        )

        result = PosDocumentoService.update_documento_cabecera_pos(
            user, documento.id, {"vendedor": v2.id}
        )

        assert result["message"] == "Documento modificado exitosamente"
        assert result["data"]["vendedor"]["value"] == v2.id

        audit = DocumentoAuditoria.objects.filter(
            documento_id=documento.id,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
        ).latest("id")
        assert audit.datos_anteriores["vendedor_id"] == v1.id
        assert audit.datos_nuevos["vendedor_id"] == v2.id

    def test_cambio_tipo_documento_registra_auditoria(self):
        user = _user_with_change_documento()
        tipo1 = TipoDocumentoFactory(activo=True, clase_documento=10)
        tipo2 = TipoDocumentoFactory(activo=True, clase_documento=10)
        doc_fecha = date(2026, 4, 15)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            tipo_de_documento=tipo1,
            fecha=doc_fecha,
        )

        result = PosDocumentoService.update_documento_cabecera_pos(
            user, documento.id, {"tipo_documento": tipo2.id}
        )

        documento.refresh_from_db()
        assert result["message"] == "Documento modificado exitosamente"
        assert documento.tipo_de_documento_id == tipo2.id

        audit = DocumentoAuditoria.objects.filter(
            documento_id=documento.id,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
        ).latest("id")
        assert audit.datos_anteriores["tipo_documento_id"] == tipo1.id
        assert audit.datos_nuevos["tipo_documento_id"] == tipo2.id

    def test_documento_pagado_tipo_documento_genera_docinv_012(self):
        user = _user_with_change_documento()
        tipo1 = TipoDocumentoFactory(activo=True, clase_documento=10)
        tipo2 = TipoDocumentoFactory(activo=True, clase_documento=10)
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            tipo_de_documento=tipo1,
        )

        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.update_documento_cabecera_pos(
                user, documento.id, {"tipo_documento": tipo2.id}
            )

        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_anular_documento_registra_auditoria(self):
        user = _user_with_change_documento()

        doc_fecha = date(2026, 3, 15)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )

        tipo_td = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tipo_de_documento=tipo_td,
        )
        DocumentoItemFactory(documento=documento, numero_item=1)

        result = PosDocumentoService.anular_documento_pos(user, documento.id)
        assert result["message"] == "Documento anulado exitosamente"
        assert result["data"]["anulado"] is True

        audit = DocumentoAuditoria.objects.get(
            documento_id=documento.id,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="Anulación documento POS",
        )
        assert audit.datos_anteriores["anulado"] is False
        assert audit.datos_nuevos["anulado"] is True

    def test_anular_documento_elimina_items_para_revertir_saldos(self):
        user = _user_with_change_documento()

        doc_fecha = date(2026, 3, 16)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )

        tipo_td = TipoDocumentoFactory(
            activo=True,
            es_documento_electronico=False,
            afecta_inventario=True,
            naturaleza="S",
        )
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tipo_de_documento=tipo_td,
        )
        DocumentoItemFactory(documento=documento, numero_item=1)

        PosDocumentoService.anular_documento_pos(user, documento.id)

        documento.refresh_from_db()
        assert documento.anulado is True
        assert not DocumentoItem.objects.filter(documento_id=documento.id).exists()

    def test_eliminar_documento_registra_auditoria(self):
        user = _user_with_change_documento()

        doc_fecha = date(2026, 3, 20)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )

        tipo_td = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tipo_de_documento=tipo_td,
        )

        result = PosDocumentoService.eliminar_documento_pos(user, documento.id)
        assert result["message"] == "Documento eliminado exitosamente"
        assert not Documento.objects.filter(id=documento.id).exists()

    def test_admin_elimina_pedido_comandado_electronico_sin_enviar_dian(self):
        """
        Admin cierra pedido comandado electrónico no enviado a DIAN (DELETE físico).
        """
        from ewoa.pos.models.kds import PosKdsItemInfo

        user = _user_with_change_documento()
        doc_fecha = date(2026, 7, 10)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        tipo_td = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tipo_de_documento=tipo_td,
            numero_documento=50,
            prefijo="POS",
        )
        DocumentoElectronicoFactory(documento=documento, estado_envio=0)
        item = DocumentoItemFactory(documento=documento, numero_item=1)
        PosKdsItemInfo.objects.create(documento_item=item)
        doc_id = documento.id

        result = PosDocumentoService.anular_documento_pos(user, doc_id)

        assert "eliminado" in result["message"].lower()
        assert not Documento.objects.filter(id=doc_id).exists()

    def test_no_admin_no_puede_cerrar_pedido_comandado(self):
        from django.contrib.auth.models import Permission

        from ewoa.pos.errors.errores_documento_pedido import (
            PosPedidoComandadoAdminRequiredError,
        )
        from ewoa.pos.models.kds import PosKdsItemInfo

        user = UserFactory(is_staff=False, is_superuser=False)
        perm = Permission.objects.get(
            codename="delete_documento",
            content_type__app_label="inventory",
            content_type__model="documento",
        )
        user.user_permissions.add(perm)

        doc_fecha = date(2026, 7, 11)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        tipo_td = TipoDocumentoFactory(activo=True, es_documento_electronico=False)
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tipo_de_documento=tipo_td,
        )
        item = DocumentoItemFactory(documento=documento, numero_item=1)
        PosKdsItemInfo.objects.create(documento_item=item)

        with pytest.raises(PosPedidoComandadoAdminRequiredError) as exc:
            PosDocumentoService.anular_documento_pos(user, documento.id)

        assert exc.value.detail["errors"][0]["code"] == "POSDOC_001"
        assert Documento.objects.filter(id=documento.id).exists()

    def test_admin_no_elimina_si_enviado_dian(self):
        from ewoa.inventory.errors.errores_documento import DocumentoEnviadoDianError
        from ewoa.inventory.models.documentos import EstadoEnvioChoices
        from ewoa.pos.models.kds import PosKdsItemInfo

        user = _user_with_change_documento()
        doc_fecha = date(2026, 7, 12)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        tipo_td = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            tipo_de_documento=tipo_td,
        )
        DocumentoElectronicoFactory(
            documento=documento, estado_envio=EstadoEnvioChoices.ENVIADO
        )
        item = DocumentoItemFactory(documento=documento, numero_item=1)
        PosKdsItemInfo.objects.create(documento_item=item)

        with pytest.raises(DocumentoEnviadoDianError):
            PosDocumentoService.anular_documento_pos(user, documento.id)

        assert Documento.objects.filter(id=documento.id).exists()

        with pytest.raises(DocumentoEnviadoDianError):
            PosDocumentoService.eliminar_documento_pos(user, documento.id)

        assert Documento.objects.filter(id=documento.id).exists()
        assert Documento.objects.get(id=documento.id).anulado is False

    def test_generar_precuenta_sin_imprimir_no_marca_auditoria(self):
        user = _user_with_change_documento()
        documento = DocumentoFactory()

        # Asegurar estado inicial
        documento.refresh_from_db()
        assert documento.precuenta_generada is False

        result = PosDocumentoService.generar_precuenta_pos(
            user, documento.id, imprimir=False
        )

        assert result["message"] == "Precuenta generada exitosamente"
        documento.refresh_from_db()
        assert documento.precuenta_generada is False
        assert (
            DocumentoAuditoria.objects.filter(
                documento_id=documento.id, motivo="Imprime precuenta"
            ).count()
            == 0
        )

    def test_generar_precuenta_con_imprimir_marca_auditoria(self):
        user = _user_with_change_documento()
        documento = DocumentoFactory()

        documento.refresh_from_db()
        assert documento.precuenta_generada is False

        PosDocumentoService.generar_precuenta_pos(user, documento.id, imprimir=True)

        documento.refresh_from_db()
        assert documento.precuenta_generada is True

        audit = DocumentoAuditoria.objects.get(
            documento_id=documento.id,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="Imprime precuenta",
        )
        assert audit.datos_nuevos["precuenta_generada"] is True

    def test_pagar_documento_genera_respuesta_impresion_y_audita(self):
        user = _user_with_change_documento()

        doc_fecha = date(2026, 3, 25)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tot_gran_total=100,
        )
        DocumentoItemFactory(
            documento=documento, cantidad=1, precio_unitario=100, tot_gran_total=100
        )
        forma_pago = FormaDePagoFactory(activo=True)

        response = PosDocumentoService.pagar_documento_pos(
            user,
            documento.id,
            {
                "documento": documento.id,
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": 100,
                        "valor_recibido": 120,
                        "propina": 10,
                    }
                ],
                "imprimir": "factura",
            },
        )

        assert isinstance(response, FileResponse)
        assert DocumentoPago.objects.filter(documento_id=documento.id).count() == 1
        assert DocumentoAuditoria.objects.filter(
            documento_id=documento.id,
            accion=DocumentoAuditoria.ACCION_MODIFICAR_DOCUMENTO,
            motivo="Paga documento POS",
        ).exists()

    @patch(
        "ewoa.pos.services.documento_factura_impresion_printnode_service."
        "send_pos_raw_ticket"
    )
    @patch(
        "ewoa.pos.services.documento_factura_impresion_printnode_service."
        "resolver_impresora_bodega",
        return_value=(99, "Impresora test"),
    )
    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_pagar_con_imprimir_factura_envia_escpos_si_hay_impresora(
        self, mock_imp, _mock_impresora, mock_printnode
    ):
        mock_imp.return_value = FileResponse(
            BytesIO(b"x"), as_attachment=False, filename="x.pdf"
        )
        mock_printnode.return_value = 12345
        user = _user_with_change_documento()
        doc_fecha = date(2026, 3, 25)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tot_gran_total=100,
        )
        DocumentoItemFactory(
            documento=documento, cantidad=1, precio_unitario=100, tot_gran_total=100
        )
        forma_pago = FormaDePagoFactory(activo=True)

        PosDocumentoService.pagar_documento_pos(
            user,
            documento.id,
            {
                "documento": documento.id,
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": 100,
                        "valor_recibido": 120,
                        "propina": 0,
                    }
                ],
                "imprimir": "factura",
            },
        )

        mock_printnode.assert_called_once()
        mock_imp.assert_called_once()

    @patch(
        "ewoa.inventory.services.dian_respuesta_espera_service."
        "DianRespuestaEsperaService.esperar_respuesta_dian",
        return_value={"exito": True, "cufe": "CUFE-TEST"},
    )
    @patch(
        "ewoa.pos.services.documento_factura_impresion_printnode_service."
        "send_pos_raw_ticket"
    )
    @patch(
        "ewoa.pos.services.documento_factura_impresion_printnode_service."
        "resolver_impresora_bodega",
        return_value=(99, "Impresora test"),
    )
    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_pagar_factura_electronica_espera_dian_antes_imprimir(
        self, mock_imp, _mock_impresora, mock_printnode, mock_esperar_dian
    ):
        mock_imp.return_value = FileResponse(
            BytesIO(b"x"), as_attachment=False, filename="x.pdf"
        )
        mock_printnode.return_value = 12345
        user = _user_with_change_documento()
        doc_fecha = date(2026, 3, 26)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        tipo_td = TipoDocumentoFactory(activo=True, es_documento_electronico=True)
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tipo_de_documento=tipo_td,
            tot_gran_total=100,
        )
        DocumentoElectronicoFactory(documento=documento, estado_envio=0)
        DocumentoItemFactory(
            documento=documento, cantidad=1, precio_unitario=100, tot_gran_total=100
        )
        forma_pago = FormaDePagoFactory(activo=True)

        PosDocumentoService.pagar_documento_pos(
            user,
            documento.id,
            {
                "documento": documento.id,
                "pagos": [{"forma_pago": forma_pago.id, "valor_pago": 100}],
                "imprimir": "factura",
            },
        )

        mock_esperar_dian.assert_called_once()
        mock_imp.assert_called_once()

    @patch(
        "ewoa.pos.services.documento_comprobante_pago_impresion_printnode_service."
        "send_pos_raw_ticket"
    )
    @patch(
        "ewoa.pos.services.documento_comprobante_pago_impresion_printnode_service."
        "resolver_impresora_bodega",
        return_value=(99, "Impresora test"),
    )
    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_pagar_con_imprimir_comprobante_envia_escpos_si_hay_impresora(
        self, mock_imp, _mock_impresora, mock_printnode
    ):
        mock_imp.return_value = FileResponse(
            BytesIO(b"x"), as_attachment=False, filename="x.pdf"
        )
        mock_printnode.return_value = 12345
        user = _user_with_change_documento()
        doc_fecha = date(2026, 3, 25)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tot_gran_total=100,
        )
        DocumentoItemFactory(
            documento=documento, cantidad=1, precio_unitario=100, tot_gran_total=100
        )
        forma_pago = FormaDePagoFactory(activo=True)

        PosDocumentoService.pagar_documento_pos(
            user,
            documento.id,
            {
                "documento": documento.id,
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": 100,
                        "propina": 10,
                    }
                ],
                "imprimir": "comprobante-pago",
            },
        )

        mock_printnode.assert_called_once()
        mock_imp.assert_called_once()
        assert mock_imp.call_args[0][1].GET["formato"] == "comprobante_pago_pdf"

    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_pagar_con_imprimir_factura_persiste_preferencia_fv(self, mock_imp):
        mock_imp.return_value = FileResponse(
            BytesIO(b"x"), as_attachment=False, filename="x.pdf"
        )
        user = _user_with_change_documento()
        doc_fecha = date(2026, 3, 25)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tot_gran_total=100,
        )
        DocumentoItemFactory(
            documento=documento, cantidad=1, precio_unitario=100, tot_gran_total=100
        )
        forma_pago = FormaDePagoFactory(activo=True)

        PosDocumentoService.pagar_documento_pos(
            user,
            documento.id,
            {
                "documento": documento.id,
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": 100,
                        "valor_recibido": 120,
                        "propina": 0,
                    }
                ],
                "imprimir": "factura",
            },
        )

        mock_imp.assert_called_once()
        _doc_id, req_pdf = mock_imp.call_args[0]
        assert _doc_id == documento.id
        assert req_pdf.GET["formato"] == "tirilla_pdf"

        fv = UsuarioImprimirMarcado.objects.get(
            usuario=user,
            configuracion=(
                UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_FACTURA
            ),
        )
        cp = UsuarioImprimirMarcado.objects.get(
            usuario=user,
            configuracion=(
                UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_COMPROBANTE
            ),
        )
        assert fv.valor_booleano is True
        assert cp.valor_booleano is False

    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_pagar_con_imprimir_comprobante_persiste_preferencia(self, mock_imp):
        mock_imp.return_value = FileResponse(
            BytesIO(b"x"), as_attachment=False, filename="x.pdf"
        )
        user = _user_with_change_documento()
        doc_fecha = date(2026, 3, 26)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            tot_gran_total=50,
        )
        DocumentoItemFactory(
            documento=documento, cantidad=1, precio_unitario=50, tot_gran_total=50
        )
        forma_pago = FormaDePagoFactory(activo=True)

        PosDocumentoService.pagar_documento_pos(
            user,
            documento.id,
            {
                "documento": documento.id,
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": 50,
                        "valor_recibido": 50,
                        "propina": 0,
                    }
                ],
                "imprimir": "comprobante-pago",
            },
        )

        mock_imp.assert_called_once()
        _doc_id, req_pdf = mock_imp.call_args[0]
        assert _doc_id == documento.id
        assert req_pdf.GET["formato"] == "comprobante_pago_pdf"

        fv = UsuarioImprimirMarcado.objects.get(
            usuario=user,
            configuracion=(
                UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_FACTURA
            ),
        )
        cp = UsuarioImprimirMarcado.objects.get(
            usuario=user,
            configuracion=(
                UsuarioImprimirMarcadoConfiguracionChoices.PAGO_DOC_IMPRIMIR_COMPROBANTE
            ),
        )
        assert fv.valor_booleano is False
        assert cp.valor_booleano is True

    def test_pagar_documento_ya_pagado_lanza_docinv_012(self):
        user = _user_with_change_documento()
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.PAGADO,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        forma_pago = FormaDePagoFactory(activo=True)

        with pytest.raises(DocumentoPagadoError) as exc:
            PosDocumentoService.pagar_documento_pos(
                user,
                documento.id,
                {
                    "documento": documento.id,
                    "pagos": [{"forma_pago": forma_pago.id, "valor_pago": 10}],
                    "imprimir": "factura",
                },
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDocumentoServiceRetrieve:
    def test_retrieve_ok_con_items_ordenados_por_numero_item(self):
        user = _user_with_change_documento()
        tipo = TipoDocumentoFactory(activo=True)
        doc_fecha = date(2026, 3, 26)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            fecha=doc_fecha,
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=3,
            cantidad=1,
            precio_unitario=10,
            tot_gran_total=10,
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            cantidad=1,
            precio_unitario=20,
            tot_gran_total=20,
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=2,
            cantidad=1,
            precio_unitario=30,
            tot_gran_total=30,
        )
        result = PosDocumentoService.retrieve_documento_pos(user, documento.id)
        assert result["message"] == "OK"
        assert result["data"]["id"] == documento.id
        nums = [it["numero_item"] for it in result["data"]["items"]]
        assert nums == [1, 2, 3]

    def test_retrieve_marca_comandado_tras_impresion_comanda(self):
        user = _user_with_change_documento()
        documento = DocumentoFactory(
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
        )
        item = DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            cantidad=2,
            precio_unitario=10,
            tot_gran_total=20,
        )
        ComandaImpresionIncrementalService.registrar_lote_impreso(
            documento.id,
            [ItemComandaImpresion(item=item, cantidad=Decimal("2"))],
        )
        result = PosDocumentoService.retrieve_documento_pos(user, documento.id)
        fila = result["data"]["items"][0]
        assert fila["id"] == item.id
        assert fila["comandado"] is True

    def test_retrieve_documento_inexistente(self):
        user = _user_with_change_documento()
        with pytest.raises(DocumentoNotFoundError):
            PosDocumentoService.retrieve_documento_pos(user, 999_999_999)

    def test_retrieve_sin_permiso_lectura(self):
        user = UserFactory()
        user.is_superuser = False
        user.is_staff = False
        user.save()
        user.user_permissions.clear()
        documento = DocumentoFactory()
        with pytest.raises(DocumentoPermissionError):
            PosDocumentoService.retrieve_documento_pos(user, documento.id)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDocumentoServiceImprimir:
    @patch("ewoa.pos.services.pos_documento_services.ConfiguracionGeneral")
    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_imprimir_default_desde_configuracion(self, mock_imprimir, mock_cfg):
        mock_cfg.pos_formato_impresion_documento.return_value = "tirilla_pdf"
        mock_imprimir.return_value = FileResponse(
            BytesIO(b"%PDF"), content_type="application/pdf"
        )
        user = _user_with_change_documento()
        documento = DocumentoFactory()
        resp = PosDocumentoService.imprimir_documento_pos(user, documento.id, None)
        assert resp is mock_imprimir.return_value
        mock_imprimir.assert_called_once()
        assert mock_imprimir.call_args[0][0] == documento.id
        req = mock_imprimir.call_args[0][1]
        assert req.GET["formato"] == "tirilla_pdf"

    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_imprimir_formato_tirilla_impresora(self, mock_imprimir):
        mock_imprimir.return_value = FileResponse(
            BytesIO(b"%PDF"), content_type="application/pdf"
        )
        user = _user_with_change_documento()
        documento = DocumentoFactory()
        PosDocumentoService.imprimir_documento_pos(
            user, documento.id, "TIRILLA_IMPRESORA"
        )
        assert mock_imprimir.call_args[0][1].GET["formato"] == "tirilla_impresora"

    def test_imprimir_formato_invalido_docinv_006(self):
        user = _user_with_change_documento()
        documento = DocumentoFactory()
        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.imprimir_documento_pos(user, documento.id, "zip")
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_006"

    @patch(
        "ewoa.pos.services.pos_documento_services."
        "DocumentoImpresionService.imprimir_documento"
    )
    def test_imprimir_comprobante_pago_usa_formato_comprobante_pago_pdf(self, mock_imp):
        mock_imp.return_value = FileResponse(
            BytesIO(b"%PDF"), content_type="application/pdf"
        )
        user = _user_with_change_documento()
        documento = DocumentoFactory()
        resp = PosDocumentoService.imprimir_comprobante_pago_pos(user, documento.id)
        assert resp is mock_imp.return_value
        mock_imp.assert_called_once()
        assert mock_imp.call_args[0][0] == documento.id
        assert mock_imp.call_args[0][1].GET["formato"] == "comprobante_pago_pdf"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDocumentoServiceDividir:
    def _doc_con_items(self, cantidad_items: int = 2, *, electronico: bool = False):
        user = _user_with_change_documento()
        bodega = BodegaFactory(activo=True)
        # Fijo: el factory usa Faker boolean y, si es electrónico, exige resolución.
        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=electronico)
        tercero = TerceroFactory(activo=True)
        vendedor = VendedoresFactory(activo=True)
        doc_fecha = date(2026, 3, 26)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        if electronico:
            ResolucionesFactory(
                tipo_documento=tipo,
                bodega=bodega,
                fecha_expedicion=date(2026, 1, 1),
                vigencia=24,
                factura_inicial=1,
                factura_final=100000,
                prefijo_facturacion=bodega.prefijo,
                fecha_hasta=date(2027, 12, 31),
            )
        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            tercero=tercero,
            vendedor=vendedor,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=doc_fecha,
        )
        seccion = PosSeccionBodega.objects.create(
            bodega=bodega,
            descripcion="Salon P",
            capacidad_mesas=5,
            prefijo=bodega.prefijo,
        )
        mesa = PosSeccionMesa.objects.create(
            seccion_bodega=seccion, descripcion="M1", capacidad=4
        )
        documento.mesa = mesa
        documento.save(update_fields=["mesa"])
        items = [
            DocumentoItemFactory(
                documento=documento,
                numero_item=i + 1,
                cantidad=1,
                precio_unitario=1000 * (i + 1),
                tot_gran_total=1000 * (i + 1),
                observaciones=f"obs {i+1}",
            )
            for i in range(cantidad_items)
        ]
        return user, documento, items

    def test_dividir_con_un_item_lanza_docinv_006(self):
        user, documento, items = self._doc_con_items(cantidad_items=1)
        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.dividir_documento_pos(
                user,
                documento.id,
                {"nuevas_mesas": [{"items": [items[0].id]}]},
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_006"

    def test_dividir_dos_items_crea_nuevo_y_origen_con_uno(self):
        user, documento, items = self._doc_con_items(cantidad_items=2)
        result = PosDocumentoService.dividir_documento_pos(
            user,
            documento.id,
            {"nuevas_mesas": [{"items": [items[0].id]}]},
        )
        assert result["message"] == "Cuenta dividida exitosamente"
        assert len(result["data"]) == 1
        nuevo_id = result["data"][0]["id"]
        assert DocumentoItem.objects.filter(documento_id=nuevo_id).count() == 1
        assert DocumentoItem.objects.filter(documento_id=documento.id).count() == 1

    def test_nuevo_documento_queda_con_documento_origen(self):
        user, documento, items = self._doc_con_items(cantidad_items=2)
        result = PosDocumentoService.dividir_documento_pos(
            user,
            documento.id,
            {"nuevas_mesas": [{"items": [items[0].id]}]},
        )
        nuevo = Documento.objects.get(id=result["data"][0]["id"])
        assert nuevo.documento_origen_id == documento.id

    def test_nuevo_y_origen_reenumeran_items_desde_uno(self):
        user, documento, items = self._doc_con_items(cantidad_items=3)
        PosDocumentoService.dividir_documento_pos(
            user,
            documento.id,
            {"nuevas_mesas": [{"items": [items[1].id, items[2].id]}]},
        )
        origen_nums = list(
            DocumentoItem.objects.filter(documento_id=documento.id).values_list(
                "numero_item", flat=True
            )
        )
        assert origen_nums == [1]
        nuevo = (
            Documento.objects.filter(documento_origen_id=documento.id)
            .order_by("-id")
            .first()
        )
        nuevo_nums = list(
            DocumentoItem.objects.filter(documento_id=nuevo.id).values_list(
                "numero_item", flat=True
            )
        )
        assert nuevo_nums == [1, 2]

    def test_dividir_conserva_observaciones_tercero_vendedor_y_totales(self):
        user, documento, items = self._doc_con_items(cantidad_items=4)
        ids_mover = [items[0].id, items[1].id]
        total_mover = sum(i.tot_gran_total for i in items if i.id in ids_mover)
        total_resta = sum(i.tot_gran_total for i in items if i.id not in ids_mover)
        result = PosDocumentoService.dividir_documento_pos(
            user,
            documento.id,
            {"nuevas_mesas": [{"items": ids_mover}]},
        )
        nuevo = Documento.objects.get(id=result["data"][0]["id"])
        obs_nuevas = list(
            DocumentoItem.objects.filter(documento_id=nuevo.id).values_list(
                "observaciones", flat=True
            )
        )
        assert "obs 1" in obs_nuevas and "obs 2" in obs_nuevas
        assert nuevo.tercero_id == documento.tercero_id
        assert nuevo.vendedor_id == documento.vendedor_id
        nuevo.refresh_from_db()
        documento.refresh_from_db()
        assert float(nuevo.tot_gran_total) == float(total_mover)
        assert float(documento.tot_gran_total) == float(total_resta)

    def test_dividir_respuesta_serializada_incluye_totales_actualizados(self):
        user, documento, items = self._doc_con_items(cantidad_items=2)
        result = PosDocumentoService.dividir_documento_pos(
            user,
            documento.id,
            {"nuevas_mesas": [{"items": [items[0].id]}]},
        )
        nuevo_db = Documento.objects.get(id=result["data"][0]["id"])
        payload_total = result["data"][0].get("tot_gran_total")
        assert payload_total is not None
        assert float(payload_total) == float(nuevo_db.tot_gran_total)

    def test_dividir_documento_pagado_lanza_docinv_012(self):
        user, documento, items = self._doc_con_items(cantidad_items=2)
        documento.estado_pago = EstadoPagoChoices.PAGADO
        documento.save(update_fields=["estado_pago"])
        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.dividir_documento_pos(
                user,
                documento.id,
                {"nuevas_mesas": [{"items": [items[0].id]}]},
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_dividir_documento_electronico_copia_documento_electronico_desde_origen(
        self,
    ):
        user, documento, items = self._doc_con_items(cantidad_items=2, electronico=True)

        doc_elec_origen = DocumentoElectronicoFactory(documento=documento)
        tipo_op_id = doc_elec_origen.tipo_de_operacion_dian_id

        result = PosDocumentoService.dividir_documento_pos(
            user,
            documento.id,
            {"nuevas_mesas": [{"items": [items[0].id]}]},
        )
        nuevo = Documento.objects.get(id=result["data"][0]["id"])
        doc_elec_nuevo = nuevo.documentos_electronicos.order_by("-id").first()

        assert doc_elec_nuevo is not None
        assert doc_elec_nuevo.tipo_de_operacion_dian_id == tipo_op_id

    def test_dividir_documento_electronico_asigna_resolucion(self):
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )

        user = _user_with_change_documento()
        bodega = BodegaFactory(activo=True)
        tipo = TipoDocumentoFactory(
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        doc_fecha = date(2026, 3, 26)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        ResolucionesFactory(
            tipo_documento=tipo,
            bodega=bodega,
            fecha_expedicion=date(2026, 1, 1),
            vigencia=24,
            factura_inicial=1,
            factura_final=100000,
            prefijo_facturacion="FVPO",
            fecha_hasta=date(2027, 12, 31),
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo=bodega.prefijo,
            numero_documento=1,
            fecha=doc_fecha,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
        )
        items = [
            DocumentoItemFactory(
                documento=documento,
                numero_item=i + 1,
                cantidad=1,
                precio_unitario=1000,
                tot_gran_total=1000,
            )
            for i in range(2)
        ]
        DocumentoElectronicoFactory(documento=documento)
        DocumentoService.asignar_resolucion_si_falta(documento)

        result = PosDocumentoService.dividir_documento_pos(
            user,
            documento.id,
            {"nuevas_mesas": [{"items": [items[0].id]}]},
        )
        nuevo = Documento.objects.get(id=result["data"][0]["id"])

        assert DocumentoResoluciones.objects.filter(documento=nuevo).exists()
        assert DocumentoResoluciones.objects.filter(documento=documento).exists()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDocumentoServiceUnir:
    def _crear_docs_para_unir(self):
        user = _user_with_change_documento()
        tipo = TipoDocumentoFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        vendedor = VendedoresFactory(activo=True)
        doc_fecha = date(2026, 3, 26)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )

        destino = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            vendedor=vendedor,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=doc_fecha,
        )
        a_unir = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            vendedor=vendedor,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=doc_fecha,
        )
        item_destino = DocumentoItemFactory(
            documento=destino,
            numero_item=1,
            cantidad=1,
            precio_unitario=1000,
            tot_gran_total=1000,
        )
        item_unir_1 = DocumentoItemFactory(
            documento=a_unir,
            numero_item=1,
            cantidad=1,
            precio_unitario=2000,
            tot_gran_total=2000,
        )
        item_unir_2 = DocumentoItemFactory(
            documento=a_unir,
            numero_item=2,
            cantidad=1,
            precio_unitario=3000,
            tot_gran_total=3000,
        )
        return user, destino, a_unir, item_destino, item_unir_1, item_unir_2

    def test_unir_si_alguno_pagado_lanza_docinv_012(self):
        user, destino, a_unir, *_ = self._crear_docs_para_unir()
        a_unir.estado_pago = EstadoPagoChoices.PAGADO
        a_unir.save(update_fields=["estado_pago"])
        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.unir_documentos_pos(
                user, destino.id, {"documento_a_unir": a_unir.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_unir_documento_a_unir_no_existe_docinv_003(self):
        user, destino, *_ = self._crear_docs_para_unir()
        with pytest.raises(DocumentoNotFoundError) as exc:
            PosDocumentoService.unir_documentos_pos(
                user, destino.id, {"documento_a_unir": 999999}
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_003"

    def test_unir_mismo_documento_lanza_docinv_006(self):
        user, destino, *_ = self._crear_docs_para_unir()
        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.unir_documentos_pos(
                user, destino.id, {"documento_a_unir": destino.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_006"

    def test_unir_mueve_items_y_elimina_documento_origen(self):
        user, destino, a_unir, item_destino, item_unir_1, item_unir_2 = (
            self._crear_docs_para_unir()
        )
        result = PosDocumentoService.unir_documentos_pos(
            user, destino.id, {"documento_a_unir": a_unir.id}
        )
        assert result["message"] == "Documentos unidos exitosamente"
        assert Documento.objects.filter(id=a_unir.id).exists() is False
        items_destino = list(
            DocumentoItem.objects.filter(documento_id=destino.id).order_by(
                "numero_item"
            )
        )
        assert len(items_destino) == 3
        ids_prod = {it.producto_id for it in items_destino}
        assert item_destino.producto_id in ids_prod
        assert item_unir_1.producto_id in ids_prod
        assert item_unir_2.producto_id in ids_prod

    def test_unir_reenumera_items_consecutivos_1_a_n(self):
        user, destino, a_unir, *_ = self._crear_docs_para_unir()
        PosDocumentoService.unir_documentos_pos(
            user, destino.id, {"documento_a_unir": a_unir.id}
        )
        nums = list(
            DocumentoItem.objects.filter(documento_id=destino.id).values_list(
                "numero_item", flat=True
            )
        )
        assert nums == [1, 2, 3]

    def test_unir_con_totales_cero_mantiene_saldo_cero(self):
        user, destino, a_unir, item_destino, item_unir_1, item_unir_2 = (
            self._crear_docs_para_unir()
        )
        DocumentoItem.objects.filter(
            id__in=[item_destino.id, item_unir_1.id, item_unir_2.id]
        ).update(
            cantidad=0,
            precio_unitario=0,
            precio_total=0,
            tot_gran_total=0,
            tot_valor_total=0,
            tot_base=0,
            tot_valor_iva=0,
            tot_base_inc=0,
            tot_valor_inc=0,
            tot_descuento=0,
        )
        PosDocumentoService.unir_documentos_pos(
            user, destino.id, {"documento_a_unir": a_unir.id}
        )
        destino.refresh_from_db()
        assert float(destino.tot_gran_total) == 0.0


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDocumentoServiceMover:
    def _crear_doc_mover(self):
        user = _user_with_change_documento()
        tipo = TipoDocumentoFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        vendedor = VendedoresFactory(activo=True)
        doc_fecha = date(2026, 3, 26)
        PeriodoFactory(
            anio=doc_fecha.year,
            mes=doc_fecha.month,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        bodega = BodegaFactory(activo=True)
        seccion = PosSeccionBodegaFactory(bodega=bodega, activo=True)
        mesa_origen = PosSeccionMesaFactory(seccion_bodega=seccion, activo=True)
        mesa_destino = PosSeccionMesaFactory(seccion_bodega=seccion, activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            vendedor=vendedor,
            mesa=mesa_origen,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=doc_fecha,
        )
        DocumentoItemFactory(documento=documento, numero_item=1)
        return user, documento, mesa_origen, mesa_destino, tercero, vendedor

    def test_mover_mesa_libre_actualiza_mesa_destino(self):
        user, documento, mesa_origen, mesa_destino, _, _ = self._crear_doc_mover()
        documento.observaciones = f"[POS_MESA:{mesa_origen.id}] nota"
        documento.save(update_fields=["observaciones"])
        result = PosDocumentoService.mover_documento_pos(
            user, documento.id, {"mesa_destino": mesa_destino.id}
        )
        assert result["message"] == "Documento movido exitosamente"
        documento.refresh_from_db()
        assert documento.mesa_id == mesa_destino.id
        assert f"[POS_MESA:{mesa_destino.id}]" in (documento.observaciones or "")
        assert documento.observaciones.count("[POS_MESA:") == 1
        assert "nota" in documento.observaciones

    def test_mover_documento_pagado_docinv_012(self):
        user, documento, _, mesa_destino, _, _ = self._crear_doc_mover()
        documento.estado_pago = EstadoPagoChoices.PAGADO
        documento.save(update_fields=["estado_pago"])
        with pytest.raises(DocumentoInvalidDataError) as exc:
            PosDocumentoService.mover_documento_pos(
                user, documento.id, {"mesa_destino": mesa_destino.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_012"

    def test_mover_documento_no_existe_docinv_003(self):
        user, _, _, mesa_destino, _, _ = self._crear_doc_mover()
        with pytest.raises(DocumentoNotFoundError) as exc:
            PosDocumentoService.mover_documento_pos(
                user, 999999, {"mesa_destino": mesa_destino.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCINV_003"

    def test_mover_mesa_destino_no_existe_messec_003(self):
        user, documento, _, _, _, _ = self._crear_doc_mover()
        with pytest.raises(PosSeccionMesaNotFoundError) as exc:
            PosDocumentoService.mover_documento_pos(
                user, documento.id, {"mesa_destino": 999999}
            )
        assert exc.value.detail["errors"][0]["code"] == "MESSEC_003"

    def test_mover_mesa_destino_inactiva_messec_007(self):
        user, documento, _, mesa_destino, _, _ = self._crear_doc_mover()
        mesa_destino.activo = False
        mesa_destino.save(update_fields=["activo"])
        with pytest.raises(PosSeccionMesaInactivaError) as exc:
            PosDocumentoService.mover_documento_pos(
                user, documento.id, {"mesa_destino": mesa_destino.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "MESSEC_007"

    def test_mover_mesa_de_otra_bodega_messec_006(self):
        user, documento, _, _, _, _ = self._crear_doc_mover()
        otra_bodega = BodegaFactory(activo=True)
        otra_seccion = PosSeccionBodegaFactory(bodega=otra_bodega, activo=True)
        mesa_otra_bodega = PosSeccionMesaFactory(
            seccion_bodega=otra_seccion, activo=True
        )
        with pytest.raises(PosSeccionMesaError) as exc:
            PosDocumentoService.mover_documento_pos(
                user, documento.id, {"mesa_destino": mesa_otra_bodega.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "MESSEC_006"

    def test_mover_mesa_destino_en_uso_messec_005(self):
        user, documento, _, mesa_destino, _, _ = self._crear_doc_mover()
        DocumentoFactory(
            mesa=mesa_destino,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=documento.fecha,
        )
        with pytest.raises(PosSeccionMesaEnUsoError) as exc:
            PosDocumentoService.mover_documento_pos(
                user, documento.id, {"mesa_destino": mesa_destino.id}
            )
        assert exc.value.detail["errors"][0]["code"] == "MESSEC_005"

    def test_mover_conserva_items_tercero_vendedor(self):
        user, documento, _, mesa_destino, tercero, vendedor = self._crear_doc_mover()
        items_antes = DocumentoItem.objects.filter(documento_id=documento.id).count()
        PosDocumentoService.mover_documento_pos(
            user, documento.id, {"mesa_destino": mesa_destino.id}
        )
        documento.refresh_from_db()
        items_despues = DocumentoItem.objects.filter(documento_id=documento.id).count()
        assert items_antes == items_despues
        assert documento.tercero_id == tercero.id
        assert documento.vendedor_id == vendedor.id


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDocumentoServicePrecuentaDescuento:
    @patch("ewoa.pos.services.pos_documento_services.ConfiguracionGeneral")
    def test_precuenta_no_duplica_descuento_con_iva_incluido(self, mock_cfg):
        """
        Con IVA incluido, descuento_valor refleja el %; no restar ambos.
        """
        mock_cfg.empresa_impuesto_incluido_en_precio.return_value = True
        mock_cfg.get_int.return_value = 0

        user = _user_with_change_documento()
        documento = DocumentoFactory(tot_gran_total=Decimal("9000.00"))
        DocumentoItemFactory(
            documento=documento,
            cantidad=1,
            precio_unitario=Decimal("10000.00"),
            descuento_porcentaje=Decimal("10"),
            descuento_valor=Decimal("1000.00"),
            tot_gran_total=Decimal("9000.00"),
        )

        payload = PosDocumentoService._build_precuenta_payload(documento, user)

        assert payload["totales"]["total_documento"] == 9000.0
        assert payload["items"][0]["total"] == 9000.0
