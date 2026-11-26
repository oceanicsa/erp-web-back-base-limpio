"""
Pruebas unitarias para DocumentoElectronicoService - Validaciones de envío
"""

from datetime import date
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import (
    DianResponsabilidad,
    DianTipoDeImpuesto,
    TerceroResponsabilidadDian,
    TerceroTipoDeImpuestoDian,
)
from ewoa.common.tests.factories import PeriodoFactory, TipoDeIdentificacionFactory
from ewoa.core.models.unidad_medida import UnidadDeMedida, UnidadDeMedidaDian
from ewoa.inventory.constants.documento_electronico_constants import DocumentoInfo
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import (
    DocumentoNotFoundError,
    DocumentoPermissionError,
)
from ewoa.inventory.errors.errores_documento_electronico import (
    DocumentoElectronicoAnuladoError,
    DocumentoElectronicoEstadoInvalidoError,
    DocumentoElectronicoFacturaOrigenAnuladaError,
    DocumentoElectronicoFacturaOrigenNoEnviadaError,
    DocumentoElectronicoFacturaOrigenNoExisteError,
    DocumentoElectronicoNoElectronicoError,
    DocumentoElectronicoNoExisteError,
    DocumentoElectronicoNoPagadoError,
    DocumentoElectronicoSinItemsError,
)
from ewoa.inventory.models.documentos import EstadoEnvioChoices, EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.services.documento_electronico_services import (
    DocumentoElectronicoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoElectronicoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TerceroFactory,
    TipoDocumentoFactory,
)

User = get_user_model()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoElectronicoServiceValidaciones:
    """
    Pruebas unitarias para validaciones de DocumentoElectronicoService.
    """

    def _create_user_with_permissions(self):
        """
        Crear usuario con permisos para ver documentos.
        """
        user = User.objects.create_user(
            username="testuser_electronico",
            email="test_electronico@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["view_documento"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _create_user_without_permissions(self):
        """
        Crear usuario sin permisos.
        """
        return User.objects.create_user(
            username="testuser_no_perm_electronico",
            email="test_no_perm_electronico@example.com",
            password="testpass123",
        )

    def _create_documento_electronico_valido(self):
        """
        Crear documento electrónico válido para envío.
        """
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=0,  # EN_EDICION
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        # Crear documento electrónico
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        documento.refresh_from_db()
        return documento, documento_electronico

    # ========== PRUEBAS DE VALIDACIONES ==========

    def test_validar_documento_sin_permisos_lanza_error(self):
        """
        Validar que sin permisos se lanza DocumentoPermissionError.
        """
        user = self._create_user_without_permissions()
        documento, _ = self._create_documento_electronico_valido()

        with pytest.raises(DocumentoPermissionError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_inexistente_lanza_error(self):
        """
        Validar que documento inexistente lanza DocumentoNotFoundError.
        """
        user = self._create_user_with_permissions()

        with pytest.raises(DocumentoNotFoundError):
            DocumentoElectronicoService.validar_documento_para_envio(user, 99999)

    def test_validar_documento_no_electronico_lanza_error(self):
        """
        Validar que documento no electrónico lanza
        DocumentoElectronicoNoElectronicoError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            es_documento_electronico=False,  # No es electrónico
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )

        with pytest.raises(DocumentoElectronicoNoElectronicoError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_anulado_lanza_error(self):
        """
        Validar que documento anulado lanza DocumentoElectronicoAnuladoError.
        """
        user = self._create_user_with_permissions()
        documento, documento_electronico = self._create_documento_electronico_valido()
        documento.anulado = True
        documento.save()

        with pytest.raises(DocumentoElectronicoAnuladoError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_pago_multiple_no_pagado_lanza_error(self):
        """
        Validar que documento con pago múltiple no pagado lanza
        DocumentoElectronicoNoPagadoError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,  # No pagado
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        with pytest.raises(DocumentoElectronicoNoPagadoError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_sin_items_lanza_error(self):
        """
        Validar que documento sin items lanza DocumentoElectronicoSinItemsError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        # NO crear items

        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        with pytest.raises(DocumentoElectronicoSinItemsError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_sin_registro_electronico_lanza_error(self):
        """
        Validar que documento sin registro electrónico lanza
        DocumentoElectronicoNoExisteError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )
        # NO crear DocumentoElectronico

        with pytest.raises(DocumentoElectronicoNoExisteError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_estado_enviado_lanza_error(self):
        """
        Validar que documento en estado ENVIADO lanza
        DocumentoElectronicoEstadoInvalidoError.
        """
        user = self._create_user_with_permissions()
        documento, documento_electronico = self._create_documento_electronico_valido()
        documento_electronico.estado_envio = EstadoEnvioChoices.ENVIADO
        documento_electronico.save()

        with pytest.raises(DocumentoElectronicoEstadoInvalidoError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_estado_error_permite_reenvio(self):
        """
        Validar que estado ERROR permite reintento de envío.
        """
        user = self._create_user_with_permissions()
        documento, documento_electronico = self._create_documento_electronico_valido()
        documento_electronico.estado_envio = EstadoEnvioChoices.ERROR
        documento_electronico.save()

        DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_nota_credito_sin_factura_origen_lanza_error(self):
        """
        Validar que NC sin factura origen lanza
        DocumentoElectronicoFacturaOrigenNoExisteError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="NCV",
            descripcion="Nota Crédito FV Electrónica",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            factura_origen=None,  # Sin factura origen
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            nota_credito_sin_doc_referenciado=False,  # Con documento referenciado
            nota_credito_con_doc_referenciado=True,
        )

        with pytest.raises(DocumentoElectronicoFacturaOrigenNoExisteError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_nota_debito_sin_factura_origen_lanza_error(self):
        """
        Validar que ND sin factura origen lanza
        DocumentoElectronicoFacturaOrigenNoExisteError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="NDV",
            descripcion="Nota Débito FV Electrónica",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            factura_origen=None,  # Sin factura origen
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            nota_debito_sin_doc_referenciado=False,  # Con documento referenciado
            nota_debito_con_doc_referenciado=True,
        )

        with pytest.raises(DocumentoElectronicoFacturaOrigenNoExisteError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_nota_credito_factura_origen_anulada_lanza_error(self):
        """
        Validar que NC con factura origen anulada lanza
        DocumentoElectronicoFacturaOrigenAnuladaError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        # Crear factura origen anulada
        tipo_doc_factura = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
        )
        factura_origen = DocumentoFactory(
            tipo_de_documento=tipo_doc_factura,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=True,  # Anulada
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        DocumentoElectronicoFactory(
            documento=factura_origen,
            estado_envio=EstadoEnvioChoices.ENVIADO,
        )

        # Crear NC
        tipo_doc_nc = TipoDocumentoFactory(
            codigo="NCV",
            descripcion="Nota Crédito FV Electrónica",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc_nc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            factura_origen=factura_origen,
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            nota_credito_sin_doc_referenciado=False,
            nota_credito_con_doc_referenciado=True,
        )

        with pytest.raises(DocumentoElectronicoFacturaOrigenAnuladaError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_nota_credito_factura_origen_no_enviada_lanza_error(self):
        """
        Validar que NC con factura origen no enviada lanza
        DocumentoElectronicoFacturaOrigenNoEnviadaError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        # Crear factura origen sin enviar
        tipo_doc_factura = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
        )
        factura_origen = DocumentoFactory(
            tipo_de_documento=tipo_doc_factura,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        DocumentoElectronicoFactory(
            documento=factura_origen,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,  # No enviada
        )

        # Crear NC
        tipo_doc_nc = TipoDocumentoFactory(
            codigo="NCV",
            descripcion="Nota Crédito FV Electrónica",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc_nc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            factura_origen=factura_origen,
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            nota_credito_sin_doc_referenciado=False,
            nota_credito_con_doc_referenciado=True,
        )

        with pytest.raises(DocumentoElectronicoFacturaOrigenNoEnviadaError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_nota_credito_factura_origen_sin_registro_electronico_lanza_error(
        self,
    ):
        """
        Validar que NC con factura origen sin registro electrónico lanza
        DocumentoElectronicoFacturaOrigenNoEnviadaError.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        # Crear factura origen sin registro electrónico
        tipo_doc_factura = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
        )
        factura_origen = DocumentoFactory(
            tipo_de_documento=tipo_doc_factura,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        # NO crear DocumentoElectronico para factura_origen

        # Crear NC
        tipo_doc_nc = TipoDocumentoFactory(
            codigo="NCV",
            descripcion="Nota Crédito FV Electrónica",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc_nc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            factura_origen=factura_origen,
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            nota_credito_sin_doc_referenciado=False,
            nota_credito_con_doc_referenciado=True,
        )

        with pytest.raises(DocumentoElectronicoFacturaOrigenNoEnviadaError):
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)

    def test_validar_documento_valido_retorna_instancias(self):
        """
        Validar que documento válido retorna instancias correctamente.
        """
        user = self._create_user_with_permissions()
        documento, documento_electronico = self._create_documento_electronico_valido()

        resultado_doc, resultado_electronico = (
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)
        )

        assert resultado_doc.id == documento.id
        assert resultado_electronico.id == documento_electronico.id

    def test_validar_nota_credito_sin_doc_referenciado_pasa_validacion(self):
        """
        Validar que NC sin documento referenciado pasa validación sin verificar factura
        origen.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="NCV",
            descripcion="Nota Crédito FV Electrónica",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            factura_origen=None,  # Sin factura origen
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            nota_credito_sin_doc_referenciado=True,  # Sin documento referenciado
            nota_credito_con_doc_referenciado=False,
        )

        # No debe lanzar error
        resultado_doc, resultado_electronico = (
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)
        )

        assert resultado_doc.id == documento.id
        assert resultado_electronico.id == documento_electronico.id

    def test_validar_nota_credito_con_factura_origen_valida_pasa_validacion(self):
        """
        Validar que NC con factura origen válida pasa validación.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        # Crear factura origen válida
        tipo_doc_factura = TipoDocumentoFactory(
            codigo="FEP",
            descripcion="Factura de Venta Electrónica",
            activo=True,
            es_documento_electronico=True,
        )
        factura_origen = DocumentoFactory(
            tipo_de_documento=tipo_doc_factura,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,  # No anulada
            fecha=date(periodo.anio, periodo.mes, 1),
        )
        DocumentoElectronicoFactory(
            documento=factura_origen,
            estado_envio=EstadoEnvioChoices.ENVIADO,  # Enviada
        )

        # Crear NC
        tipo_doc_nc = TipoDocumentoFactory(
            codigo="NCV",
            descripcion="Nota Crédito FV Electrónica",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc_nc,
            estado_edicion=0,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            factura_origen=factura_origen,
        )
        # Crear items
        bodega = BodegaFactory(activo=True)
        producto = ProductoFactory(activo=True)
        centro_costo = CentroDeCostoFactory(activo=True)
        tercero = TerceroFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )

        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
            nota_credito_sin_doc_referenciado=False,
            nota_credito_con_doc_referenciado=True,
        )

        # No debe lanzar error
        resultado_doc, resultado_electronico = (
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)
        )

        assert resultado_doc.id == documento.id
        assert resultado_electronico.id == documento_electronico.id

    def test_validar_documento_estado_enviando_pasa_validacion(self):
        """
        Validar que documento en estado ENVIANDO pasa validación.
        """
        user = self._create_user_with_permissions()
        documento, documento_electronico = self._create_documento_electronico_valido()
        documento_electronico.estado_envio = EstadoEnvioChoices.ENVIANDO
        documento_electronico.save()

        # No debe lanzar error
        resultado_doc, resultado_electronico = (
            DocumentoElectronicoService.validar_documento_para_envio(user, documento.id)
        )

        assert resultado_doc.id == documento.id
        assert resultado_electronico.id == documento_electronico.id

    def test_cargar_responsabilidades_asigna_r99pn_si_tercero_no_tiene(self):
        """
        Si el tercero no tiene responsabilidades DIAN, asigna R-99-PN.
        """
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-R99",
            descripcion="Factura de Venta Electrónica R99",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        tercero = TerceroFactory(activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            tercero=tercero,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )
        tercero = documento.tercero
        TerceroResponsabilidadDian.objects.filter(  # pylint: disable=no-member
            tercero=tercero
        ).delete()
        responsabilidad_general = (
            DianResponsabilidad.objects.create(  # pylint: disable=no-member
                codigo=DocumentoInfo.RESPONSABILIDAD_R99PN_NO_APLICA_CODIGO,
                descripcion="No aplica - Otros",
                faclatam_id=DocumentoInfo.RESPONSABILIDAD_R99PN_NO_APLICA_ID_FACLATAM,
                activo=True,
            )
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        responsabilidades = service._cargar_responsabilidades_fiscales(
            es_persona_juridica=True
        )  # pylint: disable=protected-access

        assert responsabilidades["obligaciones_id_faclatam"] == (
            DocumentoInfo.RESPONSABILIDAD_R99PN_NO_APLICA_ID_FACLATAM
        )
        assert TerceroResponsabilidadDian.objects.filter(  # pylint: disable=no-member
            tercero=tercero,
            responsabilidad=responsabilidad_general,
        ).exists()

    def test_cargar_tipo_impuesto_asigna_zz_si_tercero_no_tiene(self):
        """
        Si el tercero no tiene tipo impuesto DIAN, asigna ZZ.
        """
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-ZZ",
            descripcion="Factura de Venta Electrónica ZZ",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        tercero = TerceroFactory(activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            tercero=tercero,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )
        TerceroTipoDeImpuestoDian.objects.filter(  # pylint: disable=no-member
            tercero=tercero
        ).delete()
        tipo_impuesto_general, _ = (
            DianTipoDeImpuesto.objects.update_or_create(  # pylint: disable=no-member
                codigo=DocumentoInfo.IMPUESTO_NO_APLICA,
                defaults={
                    "descripcion": "No aplica",
                    "nombre": "No aplica",
                    "faclatam_id": DocumentoInfo.IMPUESTO_NO_APLICA_ID_FACLATAM,
                },
            )
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        tax_id = service._cargar_tipo_impuesto_dian(
            tercero
        )  # pylint: disable=protected-access

        assert tax_id == DocumentoInfo.IMPUESTO_NO_APLICA_ID_FACLATAM
        assert TerceroTipoDeImpuestoDian.objects.filter(  # pylint: disable=no-member
            tercero=tercero,
            tipo_de_impuesto=tipo_impuesto_general,
        ).exists()

    def test_resolver_unidad_medida_asigna_unidad_dian_70_si_producto_no_tiene(self):
        """
        Si el producto no tiene unidad, asigna la unidad con dian_unidad_id=70.
        """
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-UM",
            descripcion="Factura de Venta Electrónica UM",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )
        dian_unidad, _ = (
            UnidadDeMedidaDian.objects.update_or_create(  # pylint: disable=no-member
                id=DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM,
                defaults={
                    "codigo": DocumentoInfo.UNIDAD,
                    "descripcion": "Unidad",
                    "faclatam_id": DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM,
                },
            )
        )
        unidad_general, _ = (
            UnidadDeMedida.objects.update_or_create(  # pylint: disable=no-member
                codigo="UND-DIAN-70",
                defaults={
                    "descripcion": "Unidad DIAN 70",
                    "dian_unidad": dian_unidad,
                },
            )
        )
        producto = ProductoFactory(
            unidad_medida=None,
            grupo=None,
            subgrupo=None,
            tipo_inventario=None,
            tarifa_inc=None,
            tarifa_ibua=None,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        unit_measure_id = (
            service._resolver_unidad_medida_item(  # pylint: disable=protected-access
                SimpleNamespace(producto=producto)
            )
        )

        producto.refresh_from_db()
        assert unit_measure_id == DocumentoInfo.UNIDAD_MEDIDA_ID_FACLATAM
        assert producto.unidad_medida_id == unidad_general.id


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoElectronicoServiceQrDian:
    """
    Pruebas para obtención de QRStr DIAN.
    """

    CUFE = (
        "63199cf693149ca29687ed44bff987ad796e237f1152bfa0d2fc9d23e0153a7"
        "ff30f4a12da918483a9"
    )
    QR_URL = (
        "https://catalogo-vpfe.dian.gov.co/document/searchqr?documentkey=" f"{CUFE}"
    )

    def test_extraer_qr_str_desde_raiz(self):
        data = {"QRStr": self.QR_URL, "success": True}
        assert (
            DocumentoElectronicoService._extraer_qr_str_de_respuesta_faclatam(data)
            == self.QR_URL
        )

    def test_extraer_qr_str_desde_response_dian_anidado(self):
        data = {
            "success": True,
            "ResponseDian": {
                "Envelope": {
                    "Body": {
                        "SendBillSyncResponse": {
                            "SendBillSyncResult": {
                                "IsValid": "true",
                                "StatusCode": "00",
                                "QRStr": self.QR_URL,
                            }
                        }
                    }
                }
            },
        }
        assert (
            DocumentoElectronicoService._extraer_qr_str_de_respuesta_faclatam(data)
            == self.QR_URL
        )

    def test_obtener_qr_str_si_procesado_usa_cufe_si_response_object_fue_pisado(self):
        documento = DocumentoFactory()
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            response_respuesta="00",
            cufe=self.CUFE,
            response_object='{"success": true, "message": "Correo enviado"}',
        )

        qr = DocumentoElectronicoService.obtener_qr_str_si_procesado(
            documento_electronico
        )
        assert qr == self.QR_URL

    def test_obtener_qr_str_si_procesado_rechaza_documento_no_autorizado(self):
        documento = DocumentoFactory()
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ERROR,
            response_respuesta="99",
            cufe=self.CUFE,
            response_object={"QRStr": self.QR_URL},
        )

        assert (
            DocumentoElectronicoService.obtener_qr_str_si_procesado(
                documento_electronico
            )
            is None
        )

    def test_obtener_qr_str_si_procesado_acepta_enviado_con_cufe_sin_response_respuesta(
        self,
    ):
        """
        Envío por send-event-data u otra vía: ENVIADO + CUFE sin response_respuesta.
        """
        documento = DocumentoFactory()
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            response_respuesta=None,
            cufe=self.CUFE,
            response_object=None,
        )

        qr = DocumentoElectronicoService.obtener_qr_str_si_procesado(
            documento_electronico
        )
        assert qr == self.QR_URL

    def test_obtener_qr_str_si_procesado_acepta_cufe_con_estado_envio_error(self):
        documento = DocumentoFactory()
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ERROR,
            response_respuesta="00",
            cufe=self.CUFE,
            response_object='{"success": true}',
        )

        qr = DocumentoElectronicoService.obtener_qr_str_si_procesado(
            documento_electronico
        )
        assert qr == self.QR_URL

    def test_normalizar_fecha_hora_dian_sin_zona_asume_bogota(self):
        from zoneinfo import ZoneInfo

        dt = DocumentoElectronicoService._normalizar_fecha_hora_dian(
            "2026-07-06T08:38:55"
        )
        assert dt is not None
        assert dt.tzinfo == ZoneInfo("America/Bogota")
        assert dt.hour == 8
        assert dt.minute == 38

    def test_normalizar_fecha_hora_dian_utc_a_bogota(self):
        from zoneinfo import ZoneInfo

        dt = DocumentoElectronicoService._normalizar_fecha_hora_dian(
            "2026-07-06T13:38:55Z"
        )
        assert dt is not None
        assert dt.tzinfo == ZoneInfo("America/Bogota")
        assert dt.hour == 8
        assert dt.minute == 38


@pytest.mark.unit
@pytest.mark.service
class TestDocumentoElectronicoLineasGratis:
    """
    Ítems con tot_base=0 deben ir como free_of_charge (DIAN FAW01).
    """

    def _make_service(self):
        documento = SimpleNamespace(
            tipo_de_documento=SimpleNamespace(
                clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
            ),
            fecha=date(2026, 7, 21),
            valor_total_bolsas=None,
            es_detalle_gasto=False,
            _state=SimpleNamespace(db="default"),
        )
        return DocumentoElectronicoService(documento, SimpleNamespace())

    def _make_item(
        self,
        *,
        tot_base,
        precio_unitario,
        cantidad,
        precio_catalogo=None,
        descripcion="ITEM",
        codigo="COD",
    ):
        from decimal import Decimal

        precios = []
        if precio_catalogo is not None:
            precios.append(
                SimpleNamespace(
                    activo=True,
                    precio=precio_catalogo,
                    numero_precio=1,
                )
            )
        producto = SimpleNamespace(
            id=1,
            descripcion=descripcion,
            codigo=codigo,
            unidad_medida=SimpleNamespace(dian_unidad=SimpleNamespace(faclatam_id=70)),
            producto_precio=SimpleNamespace(all=lambda: precios),
        )
        return SimpleNamespace(
            producto=producto,
            producto_id=1,
            cantidad=cantidad,
            precio_unitario=precio_unitario,
            precio_total=tot_base,
            tot_base=tot_base,
            tot_descuento=Decimal("0"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
            tot_base_inc=Decimal("0"),
            impuesto_iva_porcentaje=None,
            impuesto_inc_porcentaje=None,
            icui_valor=None,
            icui_tarifa=None,
            ibua_valor=None,
            licor_valor=None,
            cigarrillo_valor=None,
            observaciones="",
        )

    def test_linea_gratis_incluye_pricing_reference_y_precio_catalogo(
        self, monkeypatch
    ):
        from decimal import Decimal

        service = self._make_service()
        item = self._make_item(
            tot_base=Decimal("0"),
            precio_unitario=Decimal("0"),
            cantidad=Decimal("1"),
            precio_catalogo=Decimal("34900.0000"),
            descripcion="TORTILLA ESPAÑOLA XL",
            codigo="tmp-gratis",
        )
        monkeypatch.setattr(service, "_ajustar_valor_impuesto_item", lambda: None)
        monkeypatch.setattr(service, "_get_documentos_items_queryset", lambda: [item])

        lineas = service._cargar_lineas_de_detalle()  # pylint: disable=protected-access

        assert len(lineas) == 1
        linea = lineas[0]
        assert linea["line_extension_amount"] == 0.0
        assert linea["free_of_charge_indicator"] is True
        assert (
            linea["reference_price_id"]
            == DocumentoInfo.PRECIO_REF_VALOR_COMERCIAL_ID_FACLATAM
        )
        assert linea["price_amount"] == 34900.0

    def test_linea_con_valor_no_es_gratis(self, monkeypatch):
        from decimal import Decimal

        service = self._make_service()
        item = self._make_item(
            tot_base=Decimal("47800"),
            precio_unitario=Decimal("23900"),
            cantidad=Decimal("2"),
            descripcion="MENU DIARIO",
            codigo="menu-diario",
        )
        monkeypatch.setattr(service, "_ajustar_valor_impuesto_item", lambda: None)
        monkeypatch.setattr(service, "_get_documentos_items_queryset", lambda: [item])

        lineas = service._cargar_lineas_de_detalle()  # pylint: disable=protected-access

        assert len(lineas) == 1
        linea = lineas[0]
        assert linea["free_of_charge_indicator"] is False
        assert "reference_price_id" not in linea
        assert linea["price_amount"] == 23900.0
        assert linea["line_extension_amount"] == 47800.0

    def test_linea_gratis_sin_precio_catalogo_lanza_error(self, monkeypatch):
        from decimal import Decimal

        service = self._make_service()
        item = self._make_item(
            tot_base=Decimal("0"),
            precio_unitario=Decimal("0"),
            cantidad=Decimal("1"),
            precio_catalogo=None,
            descripcion="OBSEQUIO SIN CATALOGO",
            codigo="sin-precio",
        )
        monkeypatch.setattr(service, "_ajustar_valor_impuesto_item", lambda: None)
        monkeypatch.setattr(service, "_get_documentos_items_queryset", lambda: [item])
        monkeypatch.setattr(
            service,
            "_resolver_precio_comercial_item",
            lambda _item: (_ for _ in ()).throw(
                ValueError("El ítem gratis no tiene precio comercial (regla FAW01).")
            ),
        )

        with pytest.raises(ValueError, match="FAW01"):
            service._cargar_lineas_de_detalle()  # pylint: disable=protected-access

    def test_resolver_precio_comercial_sin_catalogo_lanza_error(self, monkeypatch):
        from decimal import Decimal

        service = self._make_service()
        item = self._make_item(
            tot_base=Decimal("0"),
            precio_unitario=Decimal("0"),
            cantidad=Decimal("1"),
            precio_catalogo=None,
            descripcion="OBSEQUIO SIN CATALOGO",
            codigo="sin-precio",
        )
        # Evita hit a BD: simula queryset vacío de ProductoPrecio
        using_path = (
            "ewoa.inventory.services.documento_electronico_services."
            "ProductoPrecio.objects.using"
        )
        monkeypatch.setattr(
            using_path,
            lambda _db: SimpleNamespace(
                filter=lambda **_kwargs: SimpleNamespace(order_by=lambda *_a: [])
            ),
        )

        with pytest.raises(ValueError, match="FAW01"):
            service._resolver_precio_comercial_item(
                item
            )  # pylint: disable=protected-access


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoElectronicoServiceTotalesBolsas:
    """
    Totales Faclatam/DIAN cuando el documento incluye bolsas plásticas.
    """

    def test_cargar_totales_con_bolsas_no_duplica_en_tax_inclusive(self):
        from decimal import Decimal

        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-BOL",
            descripcion="Factura con bolsas",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=Decimal("400"),
            valor_total_bolsas=Decimal("300"),
            cantidad_de_bolsas=3,
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("100"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        totales = service._cargar_totales()  # pylint: disable=protected-access
        cargos = service._cargar_cargos_descuentos()  # pylint: disable=protected-access

        assert totales["line_extension_amount"] == 100.0
        assert totales["tax_inclusive_amount"] == 100.0
        assert totales["charge_total_amount"] == "300"
        assert totales["payable_amount"] == 400.0
        assert len(cargos) == 1
        assert cargos[0]["discount_id"] == DocumentoInfo.DESCUENTO_ID_FACLATAM
        assert cargos[0]["allowance_charge_reason"] == "INC BOLSAS"
        assert cargos[0]["amount"] == 300.0
        assert cargos[0]["base_amount"] == 300.0
        assert cargos[0]["multiplier_factor_numeric"] == 0.0
        assert cargos[0]["charge_indicator"] is True

    def test_cargar_totales_sin_bolsas_no_incluye_allowance_charges(self):
        from decimal import Decimal

        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-NOBOL",
            descripcion="Factura sin bolsas",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=Decimal("100"),
            valor_total_bolsas=Decimal("0"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("100"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        totales = service._cargar_totales()  # pylint: disable=protected-access
        cargos = service._cargar_cargos_descuentos()  # pylint: disable=protected-access

        assert totales["line_extension_amount"] == 100.0
        assert totales["tax_inclusive_amount"] == 100.0
        assert totales["charge_total_amount"] == "0"
        assert cargos == []

    def test_cargar_totales_descuento_linea_no_duplica_en_allowance_total(self):
        """
        FAU08/FAU14: descuento de ítem ya neteado en tot_base no va a AllowanceTotal.
        """
        from decimal import Decimal

        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-DESCL",
            descripcion="Factura con descuento línea",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            # Escenario tipo FVPO297 / doc 425: tot_descuento = suma ítems, pero
            # line_extension y payable ya están netos.
            tot_descuento=Decimal("8901"),
            tot_gran_total=Decimal("492599"),
            valor_total_bolsas=Decimal("0"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=documento,
            precio_total=Decimal("98900"),
            tot_base=Decimal("89999"),
            tot_descuento=Decimal("8901"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=documento,
            precio_total=Decimal("402600"),
            tot_base=Decimal("402600"),
            tot_descuento=Decimal("0"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        totales = service._cargar_totales()  # pylint: disable=protected-access
        descuentos_linea = (
            service._cargar_detalle_descuentos(  # pylint: disable=protected-access
                documento.documentos_items.order_by("id").first()
            )
        )

        assert totales["line_extension_amount"] == 492599.0
        assert totales["tax_inclusive_amount"] == 492599.0
        assert totales["payable_amount"] == 492599.0
        # FAU08: AllowanceTotal solo cabecera; aquí no hay → 0
        assert totales["allowance_total_amount"] in ("0", "0.0", "0.00")
        # FAU14: payable = line_extension - allowance + charge
        assert totales["payable_amount"] == totales["line_extension_amount"] - float(
            totales["allowance_total_amount"]
        ) + float(totales["charge_total_amount"])
        # El descuento de línea sigue informándose en el ítem
        assert len(descuentos_linea) == 1
        assert descuentos_linea[0]["amount"] == 8901.0

    def test_cargar_totales_fau04_linea_sin_inc_no_suma_en_tax_exclusive(self):
        """FAU04: tax_exclusive = TaxableAmount con impuesto (caso FVPO510)."""
        from decimal import Decimal

        tipo_doc = TipoDocumentoFactory(
            codigo="FVPO-FAU04",
            descripcion="Factura POS mixta INC",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=Decimal("154800"),
            valor_total_bolsas=Decimal("0"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("5177.79"),
        )
        # Campos fiscales extra en cero: la factory genera ICUI/etc. aleatorios.
        extras_sin_impuesto = {
            "tot_valor_iva": Decimal("0"),
            "impuesto_iva_porcentaje": Decimal("0"),
            "icui_valor": Decimal("0"),
            "icui_tarifa": Decimal("0"),
            "ibua_valor": Decimal("0"),
            "ibua_tarifa": Decimal("0"),
            "licor_valor": Decimal("0"),
            "licor_tarifa": Decimal("0"),
            "cigarrillo_valor": Decimal("0"),
            "cigarrillo_tarifa": Decimal("0"),
            "impuesto_icl_valor": Decimal("0"),
            "impuesto_icl_total": Decimal("0"),
            "tot_descuento": Decimal("0"),
        }
        # Línea sin INC (exenta/excluida): no aporta a TaxExclusiveAmount
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("84900"),
            tot_base_inc=Decimal("0"),
            tot_valor_inc=Decimal("0"),
            impuesto_inc_porcentaje=Decimal("0"),
            **extras_sin_impuesto,
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("50833.33"),
            tot_base_inc=Decimal("50833.33"),
            tot_valor_inc=Decimal("4066.67"),
            impuesto_inc_porcentaje=Decimal("8"),
            **extras_sin_impuesto,
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("6944.44"),
            tot_base_inc=Decimal("6944.44"),
            tot_valor_inc=Decimal("555.56"),
            impuesto_inc_porcentaje=Decimal("8"),
            **extras_sin_impuesto,
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("6944.44"),
            tot_base_inc=Decimal("6944.44"),
            tot_valor_inc=Decimal("555.56"),
            impuesto_inc_porcentaje=Decimal("8"),
            **extras_sin_impuesto,
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        totales = service._cargar_totales()  # pylint: disable=protected-access
        tax_totals, _ = (
            service._cargar_impuestos_totales()
        )  # pylint: disable=protected-access

        suma_base_items_con_impuesto = Decimal("0")
        for item in documento.documentos_items.all():
            if service._cargar_impuestos_items(
                item
            ):  # pylint: disable=protected-access
                suma_base_items_con_impuesto += Decimal(str(item.tot_base or 0))

        assert totales["line_extension_amount"] == 149622.21
        assert totales["tax_exclusive_amount"] == 64722.21
        assert float(suma_base_items_con_impuesto) == totales["tax_exclusive_amount"]
        assert len(tax_totals) == 1
        assert tax_totals[0]["taxable_amount"] == 64722.21
        assert tax_totals[0]["tax_amount"] == 5177.79

    def test_cargar_totales_fau04_linea_iva_e_inc_no_duplica_base(self):
        """
        FAU04: IVA + INC en la misma línea cuenta la base una sola vez.
        """
        from decimal import Decimal

        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-IVA-INC",
            descripcion="Factura IVA e INC",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        base = Decimal("19685.04")
        iva = Decimal("3740.16")
        inc = Decimal("1574.80")
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=base + iva + inc,
            tot_valor_iva=iva,
            tot_valor_inc=inc,
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=base,
            tot_base_inc=base,
            tot_valor_iva=iva,
            tot_valor_inc=inc,
            impuesto_iva_porcentaje=Decimal("19"),
            impuesto_inc_porcentaje=Decimal("8"),
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )
        service = DocumentoElectronicoService(documento, documento_electronico)
        totales = service._cargar_totales()  # pylint: disable=protected-access
        assert totales["line_extension_amount"] == float(base)
        assert totales["tax_exclusive_amount"] == float(base)


@pytest.mark.unit
@pytest.mark.service
class TestDocumentoElectronicoServiceTotalesFlete:
    """
    Totales Faclatam/DIAN cuando el documento incluye flete.
    """

    def test_cargar_totales_con_flete_no_duplica_en_tax_inclusive(self):
        from decimal import Decimal

        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-FLT",
            descripcion="Factura con flete",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=Decimal("350"),
            valor_flete=Decimal("250"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("100"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        totales = service._cargar_totales()  # pylint: disable=protected-access
        cargos = service._cargar_cargos_descuentos()  # pylint: disable=protected-access

        assert totales["line_extension_amount"] == 100.0
        assert totales["tax_inclusive_amount"] == 100.0
        assert totales["charge_total_amount"] == "250"
        assert totales["payable_amount"] == 350.0
        assert len(cargos) == 1
        assert cargos[0]["allowance_charge_reason"] == "FLETE"
        assert cargos[0]["amount"] == 250.0

    def test_cargos_descuentos_incluye_flete_y_bolsas(self):
        from decimal import Decimal

        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-FLTB",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            tot_gran_total=Decimal("650"),
            valor_flete=Decimal("250"),
            valor_total_bolsas=Decimal("300"),
            cantidad_de_bolsas=3,
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=documento,
            tot_base=Decimal("100"),
            tot_valor_iva=Decimal("0"),
            tot_valor_inc=Decimal("0"),
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        totales = service._cargar_totales()  # pylint: disable=protected-access
        cargos = service._cargar_cargos_descuentos()  # pylint: disable=protected-access

        assert totales["charge_total_amount"] == "550"
        assert totales["payable_amount"] == 650.0
        assert len(cargos) == 2
        razones = {c["allowance_charge_reason"] for c in cargos}
        assert razones == {"INC BOLSAS", "FLETE"}


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoElectronicoServiceDvCliente:
    """
    DV del customer en payload Faclatam cuando el tercero es NIT.
    """

    def test_cargar_datos_cliente_calcula_dv_si_nit_sin_digito_en_bd(self):
        tipo_nit = TipoDeIdentificacionFactory(
            descripcion="NIT",
            codigo_dian="31",
            faclatam_id=6,
            requiere_nombre_completo=False,
        )
        tercero = TerceroFactory(
            tipo_identificacion=tipo_nit,
            identificacion="901331542",
            digito_verificacion=None,
            activo=True,
        )
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-DV",
            descripcion="Factura DV",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            tercero=tercero,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        customer = service._cargar_datos_cliente()  # pylint: disable=protected-access

        assert customer["dv"] == 9
        assert customer["type_document_identification_id"] == 6

    def test_cargar_datos_cliente_usa_dv_de_bd_si_existe(self):
        tipo_nit = TipoDeIdentificacionFactory(
            descripcion="NIT",
            codigo_dian="31",
            faclatam_id=6,
            requiere_nombre_completo=False,
        )
        tercero = TerceroFactory(
            tipo_identificacion=tipo_nit,
            identificacion="901331542",
            digito_verificacion="7",
            activo=True,
        )
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP-DV2",
            descripcion="Factura DV BD",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            tercero=tercero,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
        )
        documento_electronico = DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )

        service = DocumentoElectronicoService(documento, documento_electronico)
        customer = service._cargar_datos_cliente()  # pylint: disable=protected-access

        assert customer["dv"] == 7
