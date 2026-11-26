"""
Pruebas unitarias para DocumentoService - Pagar Documento
"""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoDatosNoCuadranError,
    DocumentoEnviadoDianError,
    DocumentoNoPagadoError,
    DocumentoNotFoundError,
    DocumentoPagadoError,
    DocumentoPagarPermissionError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemSinItemsError
from ewoa.inventory.errors.errores_forma_pago import FormaPagoInactiveError
from ewoa.inventory.models.documentos import (
    DocumentoPago,
    EstadoEdicionChoices,
    EstadoEnvioChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices, TipoDocumento
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoElectronicoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TerceroFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

User = get_user_model()

PATCH_MODULO_CTB_USUARIO = (
    "ewoa.core.utils.plan_modulo.empresa_tiene_modulo_contabilidad_para_usuario"
)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoPagarService:
    """
    Pruebas unitarias para DocumentoService.pagar_documento.
    """

    def _create_user_with_permissions(self):
        """
        Crear usuario con permisos para pagar documentos.
        """
        user = User.objects.create_user(
            username="testuser_pagar",
            email="test_pagar@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["add_documentopago", "view_documentopago"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _create_user_without_permissions(self):
        """
        Crear usuario sin permisos para pagar documentos.
        """
        return User.objects.create_user(
            username="testuser_no_perm_pagar",
            email="test_no_perm_pagar@example.com",
            password="testpass123",
        )

    def _create_documento_para_pagar(
        self, estado_edicion=EstadoEdicionChoices.EN_EDICION
    ):
        """
        Crear documento listo para pagar.
        """
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            es_documento_electronico=False,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=estado_edicion,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
        )
        # Crear items para el documento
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
        documento.refresh_from_db()
        return documento

    def _create_forma_pago_activa(self):
        """
        Crear forma de pago activa.
        """
        return FormaDePagoFactory(activo=True)

    def _assert_pago_exitoso(
        self, resultado, documento, num_pagos=1, verificar_edicion_cerrada=True
    ):
        """Helper para validar estructura de respuesta exitosa de pago.

        Args:
            resultado: Resultado del servicio pagar_documento
            documento: Instancia del documento
            num_pagos: Número esperado de pagos (default: 1)
            verificar_edicion_cerrada: Si True, verifica que estado_edicion sea CERRADA (default: True)

        Returns:
            dict: El resultado validado
        """
        assert resultado["message"] == "Documento pagado exitosamente"
        assert resultado["data"]["documento"] == documento.id
        assert len(resultado["data"]["pagos"]) == num_pagos

        # Verificar estado del documento
        documento.refresh_from_db()
        assert documento.estado_pago == EstadoPagoChoices.PAGADO
        if verificar_edicion_cerrada:
            assert documento.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA

        return resultado

    # ========== PRUEBAS PAGAR DOCUMENTO ==========

    def test_cuando_paga_documento_sin_permiso_entonces_lanza_error_permiso(self):
        """DOCINV_001 - Usuario sin permiso para pagar"""
        user = self._create_user_without_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }

        with pytest.raises(DocumentoPagarPermissionError):
            DocumentoService.pagar_documento(user, documento.id, data)

    def test_cuando_paga_documento_con_una_forma_pago_entonces_registra_pago_exitoso(
        self,
    ):
        """
        Pago exitoso con una forma de pago.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        # Validar respuesta y estado del documento
        self._assert_pago_exitoso(resultado, documento, num_pagos=1)

        # Verificar que se creó el pago
        pagos = DocumentoPago.objects.filter(documento=documento)
        assert pagos.count() == 1
        assert pagos.first().forma_pago == forma_pago
        assert pagos.first().valor_pago == documento.tot_gran_total
        assert pagos.first().es_domicilio is False

    @patch(PATCH_MODULO_CTB_USUARIO, return_value=False)
    def test_pagar_sin_modulo_contabilidad_no_expone_retenciones_automaticas(
        self,
        _mock_modulo_ctb,
    ):
        """
        Sin plan Contabilidad: no enviar bloque de toast RF/ICA al front.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()
        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        self._assert_pago_exitoso(resultado, documento, num_pagos=1)
        assert "retenciones_automaticas" not in resultado["data"]

    @patch(PATCH_MODULO_CTB_USUARIO, return_value=True)
    def test_pagar_con_modulo_contabilidad_expone_retenciones_automaticas(
        self,
        _mock_modulo_ctb,
    ):
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()
        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        self._assert_pago_exitoso(resultado, documento, num_pagos=1)
        bloque = resultado["data"].get("retenciones_automaticas")
        assert bloque is not None
        assert "retefuente" in bloque
        assert "reteica" in bloque

    def test_cuando_paga_documento_con_es_domicilio_entonces_persiste_flag(self):
        """
        es_domicilio en el pago se guarda en DocumentoPago.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        DocumentoService.pagar_documento(
            user,
            documento.id,
            {
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": str(documento.tot_gran_total),
                        "es_domicilio": True,
                    }
                ],
            },
        )

        pago = DocumentoPago.objects.get(documento=documento)
        assert pago.es_domicilio is True
        documento.refresh_from_db()
        assert documento.forma_de_pago_id == forma_pago.id

    def test_paga_documento_con_propina_persiste_valor_propina(self):
        """Facturación/POS: valor_pago = total doc; propina va en valor_propina."""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()
        propina = Decimal("5000.00")

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                    "propina": str(propina),
                }
            ],
            "imprimir": False,
        }
        resultado = DocumentoService.pagar_documento(user, documento.id, data)
        self._assert_pago_exitoso(resultado, documento, num_pagos=1)

        pago = DocumentoPago.objects.get(documento=documento)
        assert pago.valor_pago == documento.tot_gran_total
        assert pago.valor_propina == propina

    def test_paga_documento_recibido_cubre_pago_mas_propina_sin_cambio(self):
        """recibido = total + propina → valor_cambio nulo/0."""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()
        propina = Decimal("10.00")
        total = documento.tot_gran_total
        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(total),
                    "propina": str(propina),
                    "valor_recibido": str(total + propina),
                }
            ],
            "imprimir": False,
        }
        resultado = DocumentoService.pagar_documento(user, documento.id, data)
        self._assert_pago_exitoso(resultado, documento, num_pagos=1)
        pago = DocumentoPago.objects.get(documento=documento)
        assert pago.valor_propina == propina
        assert pago.valor_cambio in (None, Decimal("0"), Decimal("0.00"))

    def test_paga_documento_recibido_menor_que_pago_mas_propina_falla(self):
        """
        Recibido < total + propina → error.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()
        propina = Decimal("10.00")
        total = documento.tot_gran_total
        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(total),
                    "propina": str(propina),
                    "valor_recibido": str(total),  # falta la propina
                }
            ],
        }
        with pytest.raises(DocumentoDatosNoCuadranError) as exc_info:
            DocumentoService.pagar_documento(user, documento.id, data)
        assert (
            "propina" in str(exc_info.value.detail).lower()
            or "recibido" in str(exc_info.value.detail).lower()
        )

    def test_paga_documento_propina_cero_no_altera_cambio(self):
        """propina 0: cambio = recibido - valor_pago."""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()
        total = documento.tot_gran_total
        recibido = total + Decimal("5000.00")
        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(total),
                    "propina": "0",
                    "valor_recibido": str(recibido),
                }
            ],
            "imprimir": False,
        }
        DocumentoService.pagar_documento(user, documento.id, data)
        pago = DocumentoPago.objects.get(documento=documento)
        assert pago.valor_propina == Decimal("0")
        assert pago.valor_cambio == Decimal("5000.00")

    def test_paga_forma_unica_pisa_cabecera_si_tenia_otra_forma(self):
        """
        Diseño B: una sola forma al pagar; no debe quedar el default del tipo.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_en_cabecera = documento.forma_de_pago
        forma_al_pagar = self._create_forma_pago_activa()
        assert forma_en_cabecera is not None
        assert forma_al_pagar.id != forma_en_cabecera.id

        data = {
            "pagos": [
                {
                    "forma_pago": forma_al_pagar.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }
        DocumentoService.pagar_documento(user, documento.id, data)
        documento.refresh_from_db()
        assert documento.forma_de_pago_id == forma_al_pagar.id
        assert DocumentoPago.objects.get(documento=documento).forma_pago_id == (
            forma_al_pagar.id
        )

    @patch(
        "ewoa.inventory.services.reenvio_facturacion_electronica_service.ejecutar_envio_facturacion_electronica"
    )
    def test_paga_documento_electronico_encola_facturacion_electronica(
        self, mock_encolar
    ):
        """
        Tras pagar un documento electrónico se encola envío a Faclatam.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumento.objects.filter(codigo="FEP").first()
        if tipo_doc is None:
            tipo_doc = TipoDocumentoFactory(
                codigo="FEP",
                descripcion="Factura electrónica POS",
                activo=True,
                es_documento_electronico=True,
                cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
            )
        else:
            tipo_doc.es_documento_electronico = True
            tipo_doc.cab_req_forma_pago = CabReqFormaPagoChoices.SI_UNICO
            tipo_doc.save(
                update_fields=["es_documento_electronico", "cab_req_forma_pago"]
            )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
        )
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
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }

        DocumentoService.pagar_documento(user, documento.id, data)

        mock_encolar.assert_called_once()
        assert mock_encolar.call_args.kwargs["documento_id"] == documento.id

    def test_factura_compra_xml_enviada_permite_pagar(self):
        """
        FC con CUFE proveedor (ENVIADO) importada por XML sí se puede pagar.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FC",
            descripcion="Factura de Compra",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("327845.00"),
        )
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
            cantidad=1,
            costo_unitario=327845.0,
            precio_unitario=327845.0,
        )
        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ENVIADO,
            cufe="cufe-proveedor-xml",
        )
        forma_pago = self._create_forma_pago_activa()
        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }

        with patch(
            "ewoa.inventory.services.reenvio_facturacion_electronica_service.ejecutar_envio_facturacion_electronica"
        ) as mock_encolar:
            resultado = DocumentoService.pagar_documento(user, documento.id, data)

        self._assert_pago_exitoso(resultado, documento, num_pagos=1)
        mock_encolar.assert_not_called()

    def test_venta_electronica_enviada_bloquea_pagar(self):
        """
        FE de venta ya enviada a DIAN no se puede volver a pagar.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            es_documento_electronico=True,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=BodegaFactory(activo=True),
            producto=ProductoFactory(activo=True),
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=TerceroFactory(activo=True),
            cantidad=1,
            costo_unitario=100000.0,
            precio_unitario=100000.0,
        )
        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.ENVIADO,
        )
        forma_pago = self._create_forma_pago_activa()
        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
            "imprimir": False,
        }

        with pytest.raises(DocumentoEnviadoDianError):
            DocumentoService.pagar_documento(user, documento.id, data)

    @patch(
        "ewoa.inventory.services.reenvio_facturacion_electronica_service.ejecutar_envio_facturacion_electronica",
        side_effect=RuntimeError("Faclatam no disponible"),
    )
    def test_falla_encolado_fe_no_revierte_pago(self, _mock_encolar):
        """
        Un fallo al encolar FE no revierte el pago.
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FEP2",
            descripcion="Factura electrónica",
            activo=True,
            es_documento_electronico=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("50000.00"),
        )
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
            cantidad=5,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )
        DocumentoElectronicoFactory(
            documento=documento,
            estado_envio=EstadoEnvioChoices.SIN_ENVIAR,
        )
        forma_pago = self._create_forma_pago_activa()

        resultado = DocumentoService.pagar_documento(
            user,
            documento.id,
            {
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": str(documento.tot_gran_total),
                    }
                ],
                "imprimir": False,
            },
        )

        self._assert_pago_exitoso(resultado, documento)

    def test_paga_documento_no_electronico_no_encola_facturacion(
        self,
    ):
        """
        Documentos no electrónicos no disparan encolado FE.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        with patch(
            "ewoa.inventory.services.reenvio_facturacion_electronica_service.ejecutar_envio_facturacion_electronica"
        ) as mock_encolar:
            DocumentoService.pagar_documento(
                user,
                documento.id,
                {
                    "pagos": [
                        {
                            "forma_pago": forma_pago.id,
                            "valor_pago": str(documento.tot_gran_total),
                        }
                    ],
                    "imprimir": False,
                },
            )
            mock_encolar.assert_not_called()

    def test_cuando_paga_documento_con_dos_formas_pago_entonces_registra_pagos_exitosos(
        self,
    ):
        """
        Pago exitoso con dos formas de pago (pago múltiple)
        """
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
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
        documento.refresh_from_db()

        forma_pago1 = self._create_forma_pago_activa()
        forma_pago2 = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago1.id,
                    "valor_pago": "60000.00",
                },
                {
                    "forma_pago": forma_pago2.id,
                    "valor_pago": "40000.00",
                },
            ],
            "imprimir": False,
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        # Validar respuesta y estado del documento
        self._assert_pago_exitoso(resultado, documento, num_pagos=2)

        # Verificar que se crearon los pagos
        pagos = DocumentoPago.objects.filter(documento=documento)
        assert pagos.count() == 2

    def test_cuando_paga_documento_inexistente_entonces_lanza_error(self):
        """DOCINV_003 - Documento no existe"""
        user = self._create_user_with_permissions()

        data = {
            "pagos": [
                {
                    "forma_pago": 1,
                    "valor_pago": "100000.00",
                }
            ],
        }

        with pytest.raises(DocumentoNotFoundError):
            DocumentoService.pagar_documento(user, 99999, data)

    def test_cuando_paga_documento_anulado_entonces_lanza_error(self):
        """DOCINV_010 - Documento anulado"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        documento.anulado = True
        documento.save()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
        }

        with pytest.raises(DocumentoAnuladoError):
            DocumentoService.pagar_documento(user, documento.id, data)

    def test_cuando_paga_documento_ya_pagado_entonces_lanza_error(self):
        """DOCINV_012 - Documento ya pagado"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        documento.estado_pago = EstadoPagoChoices.PAGADO
        documento.save()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
        }

        with pytest.raises(DocumentoPagadoError):
            DocumentoService.pagar_documento(user, documento.id, data)

    def test_cuando_paga_documento_sin_datos_pago_entonces_lanza_error(self):
        """DOCINV_006 - Sin datos de pago"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()

        data = {"pagos": []}

        with pytest.raises(DocumentoDatosNoCuadranError) as exc_info:
            DocumentoService.pagar_documento(user, documento.id, data)

        assert "Debe proporcionar al menos un pago" in str(exc_info.value.detail)

    def test_cuando_paga_documento_con_edicion_abierta_entonces_cierra_edicion(self):
        """
        Pago con estado edición abierta cambia a cerrada.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar(
            estado_edicion=EstadoEdicionChoices.EN_EDICION
        )
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        assert resultado["message"] == "Documento pagado exitosamente"
        documento.refresh_from_db()
        assert documento.estado_edicion == EstadoEdicionChoices.EDICION_CERRADA
        assert documento.estado_pago == EstadoPagoChoices.PAGADO

    def test_cuando_paga_documento_con_edicion_cerrada_entonces_mantiene_cerrada(self):
        """
        Pago con estado edición cerrada se mantiene cerrada.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar(
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA
        )
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        # Validar respuesta y estado del documento
        self._assert_pago_exitoso(resultado, documento, num_pagos=1)

    def test_cuando_paga_documento_tipo_sin_pago_multiple_con_multiples_pagos_entonces_lanza_error(
        self,
    ):
        """DOCINV_006 - Tipo documento sin pago múltiple con múltiples pagos"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,  # No permite múltiple
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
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
        documento.refresh_from_db()

        forma_pago1 = self._create_forma_pago_activa()
        forma_pago2 = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago1.id,
                    "valor_pago": "60000.00",
                },
                {
                    "forma_pago": forma_pago2.id,
                    "valor_pago": "40000.00",
                },
            ],
        }

        with pytest.raises(DocumentoDatosNoCuadranError) as exc_info:
            DocumentoService.pagar_documento(user, documento.id, data)

        assert "no requiere pago múltiple" in str(exc_info.value.detail).lower()

    def test_cuando_paga_documento_con_forma_pago_inactiva_entonces_lanza_error(self):
        """FORPAG_007 - Forma de pago inactiva"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = FormaDePagoFactory(activo=False)  # Inactiva

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
        }

        with pytest.raises(FormaPagoInactiveError):
            DocumentoService.pagar_documento(user, documento.id, data)

    def test_cuando_paga_documento_sin_items_entonces_lanza_error(self):
        """ITEMINV_007 - Documento sin items"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
        )
        # NO crear items
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                }
            ],
        }

        with pytest.raises(DocumentoItemSinItemsError):
            DocumentoService.pagar_documento(user, documento.id, data)

    def test_cuando_paga_documento_con_total_no_coincidente_entonces_lanza_error(self):
        """DOCINV_006 - Total pagado no coincide con total documento"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": "50000.00",  # Menor al total
                }
            ],
        }

        with pytest.raises(DocumentoDatosNoCuadranError) as exc_info:
            DocumentoService.pagar_documento(user, documento.id, data)

        assert (
            "no cuadran" in str(exc_info.value.detail).lower()
            or "no corresponde" in str(exc_info.value.detail).lower()
            or "no coincide" in str(exc_info.value.detail).lower()
        )

    def test_cuando_paga_documento_con_valor_recibido_menor_entonces_lanza_error(self):
        """DOCINV_006 - Valor recibido menor al valor del pago"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                    "valor_recibido": "50000.00",  # Menor al valor_pago
                }
            ],
        }

        with pytest.raises(DocumentoDatosNoCuadranError) as exc_info:
            DocumentoService.pagar_documento(user, documento.id, data)

        assert "valor recibido" in str(exc_info.value.detail).lower()

    def test_cuando_paga_documento_con_valor_recibido_igual_entonces_registra_sin_cambio(
        self,
    ):
        """
        Pago exitoso con valor recibido igual al valor del pago.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                    "valor_recibido": str(documento.tot_gran_total),
                }
            ],
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        # Validar respuesta y estado del documento (sin verificar edición cerrada)
        self._assert_pago_exitoso(
            resultado, documento, num_pagos=1, verificar_edicion_cerrada=False
        )

        # Verificar que se calculó el cambio (debe ser 0)
        pago = DocumentoPago.objects.get(documento=documento)
        # Cuando valor_recibido == valor_pago, el servicio guarda None en valor_cambio
        assert pago.valor_cambio is None

    def test_cuando_paga_documento_con_valor_recibido_mayor_entonces_registra_cambio(
        self,
    ):
        """
        Pago exitoso con valor recibido mayor al valor del pago (cambio)
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        valor_recibido = documento.tot_gran_total + Decimal("10000.00")

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": str(documento.tot_gran_total),
                    "valor_recibido": str(valor_recibido),
                }
            ],
        }

        resultado = DocumentoService.pagar_documento(user, documento.id, data)

        # Validar respuesta y estado del documento (sin verificar edición cerrada)
        self._assert_pago_exitoso(
            resultado, documento, num_pagos=1, verificar_edicion_cerrada=False
        )

        # Verificar que se calculó el cambio
        pago = DocumentoPago.objects.get(documento=documento)
        cambio_esperado = valor_recibido - documento.tot_gran_total
        assert pago.valor_cambio == cambio_esperado

    def test_cuando_paga_documento_con_forma_pago_duplicada_entonces_lanza_error(self):
        """DOCINV_006 - Forma de pago duplicada en la lista de pagos"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_MULTIPLE,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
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
        documento.refresh_from_db()

        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": "50000.00",
                },
                {
                    "forma_pago": forma_pago.id,  # Duplicada
                    "valor_pago": "50000.00",
                },
            ],
        }

        with pytest.raises(DocumentoDatosNoCuadranError) as exc_info:
            DocumentoService.pagar_documento(user, documento.id, data)

        assert "duplicada" in str(exc_info.value.detail).lower()

    def test_cuando_paga_documento_con_valor_pago_cero_entonces_lanza_error(self):
        """DOCINV_006 - Valor de pago igual a cero"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_pagar()
        forma_pago = self._create_forma_pago_activa()

        data = {
            "pagos": [
                {
                    "forma_pago": forma_pago.id,
                    "valor_pago": "0.00",
                }
            ],
        }

        with pytest.raises(DocumentoDatosNoCuadranError) as exc_info:
            DocumentoService.pagar_documento(user, documento.id, data)

        assert "mayor a cero" in str(exc_info.value.detail).lower()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoRevertirPagoService:
    """
    Pruebas unitarias para DocumentoService.revertir_pago.
    """

    def _create_user_with_permissions(self):
        """
        Crear usuario con permisos para revertir pago.
        """
        user = User.objects.create_user(
            username="testuser_revertir",
            email="test_revertir@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["delete_documentopago", "view_documentopago"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _create_user_without_permissions(self):
        """
        Crear usuario sin permisos para revertir pago.
        """
        return User.objects.create_user(
            username="testuser_no_perm_revertir",
            email="test_no_perm_revertir@example.com",
            password="testpass123",
        )

    def _create_documento_pagado(self):
        """
        Crear documento pagado con pagos.
        """
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            estado_pago=EstadoPagoChoices.PAGADO,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
            tot_gran_total=Decimal("100000.00"),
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

        # Crear pagos
        forma_pago = FormaDePagoFactory(activo=True)
        usuario_pago = UserFactory()
        DocumentoPago.objects.create(
            documento=documento,
            forma_pago=forma_pago,
            valor_pago=documento.tot_gran_total,
            usuario=usuario_pago,
        )

        documento.refresh_from_db()
        return documento

    def test_cuando_revierte_pago_sin_permiso_entonces_lanza_error_permiso(self):
        """DOCINV_001 - Usuario sin permiso para revertir pago"""
        user = self._create_user_without_permissions()
        documento = self._create_documento_pagado()

        with pytest.raises(DocumentoPagarPermissionError):
            DocumentoService.revertir_pago(user, documento.id)

    def test_cuando_revierte_pago_entonces_elimina_pagos_exitosamente(self):
        """
        Revertir pago exitoso.
        """
        user = self._create_user_with_permissions()
        documento = self._create_documento_pagado()

        # Verificar que existe el pago antes
        assert DocumentoPago.objects.filter(documento=documento).count() == 1
        assert documento.estado_pago == EstadoPagoChoices.PAGADO

        resultado = DocumentoService.revertir_pago(user, documento.id)

        assert resultado["message"] == "Pago del documento revertido exitosamente"
        assert resultado["data"]["documento"] == documento.id

        # Verificar que se eliminó el pago
        documento.refresh_from_db()
        assert documento.estado_pago == EstadoPagoChoices.SIN_PAGAR
        assert DocumentoPago.objects.filter(documento=documento).count() == 0

    def test_cuando_revierte_pago_documento_inexistente_entonces_lanza_error(self):
        """DOCINV_003 - Documento no existe"""
        user = self._create_user_with_permissions()

        with pytest.raises(DocumentoNotFoundError):
            DocumentoService.revertir_pago(user, 99999)

    def test_cuando_revierte_pago_documento_anulado_entonces_lanza_error(self):
        """DOCINV_010 - Documento anulado"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_pagado()
        documento.anulado = True
        documento.save()

        with pytest.raises(DocumentoAnuladoError):
            DocumentoService.revertir_pago(user, documento.id)

    def test_cuando_revierte_pago_documento_no_pagado_entonces_lanza_error(self):
        """DOCINV_011 - Documento no pagado"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,  # No pagado
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 1),
        )

        with pytest.raises(DocumentoNoPagadoError):
            DocumentoService.revertir_pago(user, documento.id)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoObtenerDatosPagoService:
    """
    Pruebas unitarias para DocumentoService.obtener_datos_para_pagar_documento.
    """

    def _create_user_with_permissions(self):
        """
        Crear usuario con permisos para obtener datos de pago.
        """
        user = User.objects.create_user(
            username="testuser_datos_pago",
            email="test_datos_pago@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["view_documentopago"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _create_user_without_permissions(self):
        """
        Crear usuario sin permisos.
        """
        return User.objects.create_user(
            username="testuser_no_perm_datos",
            email="test_no_perm_datos@example.com",
            password="testpass123",
        )

    def test_cuando_obtiene_datos_pago_sin_permiso_entonces_lanza_error_permiso(self):
        """DOCINV_001 - Usuario sin permiso"""
        user = self._create_user_without_permissions()

        with pytest.raises(DocumentoPagarPermissionError):
            DocumentoService.obtener_datos_para_pagar_documento(user)

    def test_cuando_obtiene_datos_pago_entonces_retorna_formas_pago_exitosamente(self):
        """
        Obtener datos para pago exitoso.
        """
        user = self._create_user_with_permissions()

        # Crear formas de pago activas
        forma_pago1 = FormaDePagoFactory(activo=True, descripcion="Efectivo")
        forma_pago2 = FormaDePagoFactory(activo=True, descripcion="Tarjeta")
        forma_pago3 = FormaDePagoFactory(activo=True, descripcion="Transferencia")

        # Crear configuraciones (opcional)
        ConfiguracionGeneral.objects.create(
            configuracion="pago_doc_forma_pago_predeterminada",
            valor_numero=forma_pago1.id,
        )
        ConfiguracionGeneral.objects.create(
            configuracion="pago_doc_forma_pago_efectivo",
            valor_numero=forma_pago1.id,
        )

        resultado = DocumentoService.obtener_datos_para_pagar_documento(user)

        assert resultado["message"] == "Datos para pagar documento"
        assert "formas_de_pago" in resultado["data"]
        assert len(resultado["data"]["formas_de_pago"]) >= 3  # Al menos las creadas
        assert "forma_de_pago_predeterminada" in resultado["data"]
        assert "forma_de_pago_efectivo" in resultado["data"]
        assert "usuario_imprimir_marcado" in resultado["data"]
        assert "usuario_imprimir_marcado_fv" in resultado["data"]
        assert "usuario_imprimir_marcado_comprobante" in resultado["data"]
        assert resultado["data"]["usuario_imprimir_marcado_fv"] is False
        assert resultado["data"]["usuario_imprimir_marcado_comprobante"] is False

        # Verificar que las formas de pago están en la respuesta
        formas_pago_ids = [
            fp["forma_pago"] for fp in resultado["data"]["formas_de_pago"]
        ]
        assert forma_pago1.id in formas_pago_ids
        assert forma_pago2.id in formas_pago_ids
        assert forma_pago3.id in formas_pago_ids

    def test_cuando_obtiene_datos_pago_sin_configuraciones_entonces_retorna_valores_nulos(
        self,
    ):
        """
        Obtener datos sin configuraciones predeterminadas.
        """
        user = self._create_user_with_permissions()

        # Crear formas de pago activas
        FormaDePagoFactory(activo=True)
        FormaDePagoFactory(activo=True)

        resultado = DocumentoService.obtener_datos_para_pagar_documento(user)

        assert resultado["message"] == "Datos para pagar documento"
        assert resultado["data"]["forma_de_pago_predeterminada"] is None
        assert resultado["data"]["forma_de_pago_efectivo"] is None
        assert resultado["data"]["usuario_imprimir_marcado"] is False
        assert resultado["data"]["usuario_imprimir_marcado_fv"] is False
        assert resultado["data"]["usuario_imprimir_marcado_comprobante"] is False

    def test_cuando_obtiene_datos_pago_entonces_retorna_solo_formas_activas(self):
        """
        Solo retorna formas de pago activas.
        """
        user = self._create_user_with_permissions()

        # Crear formas de pago activas e inactivas
        forma_activa1 = FormaDePagoFactory(activo=True)
        forma_activa2 = FormaDePagoFactory(activo=True)
        FormaDePagoFactory(activo=False)  # Inactiva
        FormaDePagoFactory(activo=False)  # Inactiva

        resultado = DocumentoService.obtener_datos_para_pagar_documento(user)

        formas_pago_ids = [
            fp["forma_pago"] for fp in resultado["data"]["formas_de_pago"]
        ]

        # Solo deben estar las activas
        assert forma_activa1.id in formas_pago_ids
        assert forma_activa2.id in formas_pago_ids
        assert len(resultado["data"]["formas_de_pago"]) == 2

    def test_persistir_modo_pago_pos_invierte_preferencia_fv_comprobante(self):
        """
        Solo una preferencia FV/comprobante puede quedar en True.
        """
        user = self._create_user_with_permissions()
        DocumentoService._persistir_preferencia_imprimir_modo_pago_pos(user, "factura")
        fv, cp = DocumentoService._leer_preferencias_imprimir_pago_documento(user)
        assert fv is True
        assert cp is False
        DocumentoService._persistir_preferencia_imprimir_modo_pago_pos(
            user, "comprobante-pago"
        )
        fv, cp = DocumentoService._leer_preferencias_imprimir_pago_documento(user)
        assert fv is False
        assert cp is True

    def test_revertir_pago_deja_documento_abierto_y_sin_pagar(self):
        user = UserFactory()
        perm_add_pago = Permission.objects.get(
            codename="add_documentopago",
            content_type__app_label="inventory",
            content_type__model="documentopago",
        )
        perm_delete_pago = Permission.objects.get(
            codename="delete_documentopago",
            content_type__app_label="inventory",
            content_type__model="documentopago",
        )
        user.user_permissions.add(perm_add_pago, perm_delete_pago)
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(2024, 1, 1),
            tot_gran_total=Decimal("100000.00"),
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=BodegaFactory(activo=True),
            producto=ProductoFactory(activo=True),
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=TerceroFactory(activo=True),
            cantidad=10,
            costo_unitario=10000.0,
            precio_unitario=10000.0,
        )
        forma_pago = FormaDePagoFactory(activo=True)

        DocumentoService.pagar_documento(
            user,
            documento.id,
            {
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": str(documento.tot_gran_total),
                    }
                ]
            },
        )
        out = DocumentoService.revertir_pago(user, documento.id)
        assert out["message"] == "Pago del documento revertido exitosamente"
        documento.refresh_from_db()
        assert documento.estado_pago == EstadoPagoChoices.SIN_PAGAR
        assert documento.estado_edicion == EstadoEdicionChoices.EN_EDICION

    def test_cerrar_y_abrir_edicion_cambia_estado(self):
        user = UserFactory()
        perm_change_doc = Permission.objects.get(
            codename="change_documento",
            content_type__app_label="inventory",
            content_type__model="documento",
        )
        user.user_permissions.add(perm_change_doc)
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        documento = DocumentoFactory(
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            estado_pago=EstadoPagoChoices.SIN_PAGAR,
            anulado=False,
            fecha=date(2024, 1, 1),
            tot_gran_total=Decimal("100000.00"),
            tipo_de_documento=TipoDocumentoFactory(
                activo=True,
                cab_req_forma_pago=CabReqFormaPagoChoices.NO,
                modo_interfaz_cxc=0,
                modo_interfaz_cxp=0,
            ),
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=BodegaFactory(activo=True),
            producto=ProductoFactory(activo=True),
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=TerceroFactory(activo=True),
            cantidad=1,
            costo_unitario=100000.0,
            precio_unitario=100000.0,
        )

        res_cerrar = DocumentoService.cerrar_edicion(user, documento.id)
        assert res_cerrar["data"]["estado_edicion"] == int(
            EstadoEdicionChoices.EDICION_CERRADA
        )

        res_abrir = DocumentoService.abrir_edicion(user, documento.id)
        assert res_abrir["data"]["estado_edicion"] == int(
            EstadoEdicionChoices.EN_EDICION
        )


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestActualizarFechaEnvioElectronicoAlPagar:
    """
    Actualización de fecha al pagar documentos electrónicos de días anteriores.
    """

    @patch(
        "ewoa.inventory.services.documento_services.DocumentoElectronico.objects.filter"
    )
    @patch.object(DocumentoService, "validate_fecha_periodo")
    @patch(
        "django.utils.timezone.localdate",
        return_value=date(2024, 1, 15),
    )
    def test_actualiza_fecha_si_es_anterior(
        self, _mock_localdate, mock_validate_periodo, mock_filter
    ):
        from unittest.mock import MagicMock

        mock_filter.return_value.exists.return_value = False
        documento = MagicMock()
        documento.es_documento_electronico.return_value = True
        documento.fecha = date(2024, 1, 10)
        documento.fecha_cierre = date(2024, 1, 10)

        ok = DocumentoService._actualizar_fecha_para_envio_electronico_si_aplica(
            documento, user=None
        )

        assert ok is True
        assert documento.fecha == date(2024, 1, 15)
        assert documento.fecha_cierre == date(2024, 1, 10)
        documento.save.assert_called_once()
        mock_validate_periodo.assert_called_once_with(date(2024, 1, 15))

    def test_usa_fecha_calendario_no_operativa_al_cerrar_dia_atrasado(self):
        """
        Cerrando el 20 estando en el 21: debe emitir con fecha 21 (Bogotá).
        """
        from unittest.mock import MagicMock, patch

        documento = MagicMock()
        documento.es_documento_electronico.return_value = True
        documento.fecha = date(2026, 7, 20)
        documento.fecha_cierre = date(2026, 7, 20)

        with (
            patch(
                "django.utils.timezone.localdate",
                return_value=date(2026, 7, 21),
            ),
            patch(
                "ewoa.inventory.services.documento_services.DocumentoElectronico.objects.filter"
            ) as mock_filter,
            patch.object(DocumentoService, "validate_fecha_periodo"),
            patch(
                "ewoa.pos.utils.fecha_operativa.obtener_fecha_operativa_pos",
                return_value=date(2026, 7, 20),
            ) as mock_operativa,
        ):
            mock_filter.return_value.exists.return_value = False
            ok = DocumentoService._actualizar_fecha_para_envio_electronico_si_aplica(
                documento, user=None
            )

        assert ok is True
        assert documento.fecha == date(2026, 7, 21)
        assert documento.fecha_cierre == date(2026, 7, 20)
        mock_operativa.assert_not_called()

    def test_fecha_cierre_usa_dia_operativo_pos_si_falta(self):
        """
        Sin fecha_cierre: resolver turno POS antes de mover fecha DIAN.
        """
        from unittest.mock import MagicMock, patch

        documento = MagicMock()
        documento.es_documento_electronico.return_value = True
        documento.fecha = date(2026, 9, 8)
        documento.fecha_cierre = None

        with (
            patch(
                "django.utils.timezone.localdate",
                return_value=date(2026, 9, 9),
            ),
            patch(
                "ewoa.inventory.services.documento_services.DocumentoElectronico.objects.filter"
            ) as mock_filter,
            patch.object(DocumentoService, "validate_fecha_periodo"),
            patch(
                "ewoa.pos.utils.fecha_operativa.resolver_fecha_cierre_para_documento_pos",
                return_value=date(2026, 9, 8),
            ) as mock_resolver,
        ):
            mock_filter.return_value.exists.return_value = False
            ok = DocumentoService._actualizar_fecha_para_envio_electronico_si_aplica(
                documento, user=None
            )

        assert ok is True
        assert documento.fecha == date(2026, 9, 9)
        assert documento.fecha_cierre == date(2026, 9, 8)
        mock_resolver.assert_called_once_with(documento, user=None)

    @patch(
        "django.utils.timezone.localdate",
        return_value=date(2024, 1, 15),
    )
    def test_no_actualiza_si_fecha_ya_es_operativa(self, _mock_localdate):
        from unittest.mock import MagicMock

        documento = MagicMock()
        documento.es_documento_electronico.return_value = True
        documento.fecha = date(2024, 1, 15)

        ok = DocumentoService._actualizar_fecha_para_envio_electronico_si_aplica(
            documento, user=None
        )

        assert ok is False
        documento.save.assert_not_called()

    def test_no_actualiza_si_no_es_electronico(self):
        from unittest.mock import MagicMock

        documento = MagicMock()
        documento.es_documento_electronico.return_value = False
        documento.fecha = date(2024, 1, 10)

        ok = DocumentoService._actualizar_fecha_para_envio_electronico_si_aplica(
            documento, user=None
        )

        assert ok is False
        documento.save.assert_not_called()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestEsperarDianAntesImprimirFactura:
    @patch(
        "ewoa.inventory.services.dian_respuesta_espera_service."
        "DianRespuestaEsperaService.esperar_respuesta_dian",
        return_value={"exito": True},
    )
    def test_factura_electronica_espera_dian(self, mock_esperar):
        tipo = TipoDocumentoFactory(es_documento_electronico=True)
        documento = DocumentoFactory(tipo_de_documento=tipo)

        ok = DocumentoService._esperar_dian_antes_imprimir_factura_si_aplica(
            documento.id, "factura"
        )

        assert ok is True
        mock_esperar.assert_called_once_with(documento.id, using_db=None)

    def test_no_electronico_no_espera(self):
        tipo = TipoDocumentoFactory(es_documento_electronico=False)
        documento = DocumentoFactory(tipo_de_documento=tipo)

        ok = DocumentoService._esperar_dian_antes_imprimir_factura_si_aplica(
            documento.id, "factura"
        )

        assert ok is True

    @patch(
        "ewoa.inventory.services.documento_services."
        "DocumentoService._esperar_dian_antes_imprimir_factura_si_aplica",
        return_value=True,
    )
    def test_erp_pyme_reusa_espera_dian_como_imprimir(self, mock_esperar):
        tipo = TipoDocumentoFactory(es_documento_electronico=True)
        documento = DocumentoFactory(tipo_de_documento=tipo)

        ok = DocumentoService._esperar_dian_antes_erp_pyme_si_aplica(documento.id)

        assert ok is True
        mock_esperar.assert_called_once_with(documento.id, "factura", using_db=None)
