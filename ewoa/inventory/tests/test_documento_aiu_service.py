"""
Pruebas unitarias para DocumentoAiuService
Basado en el documento funcional: FUNCIONAL DOCUMENTO INVENTARIOS - AIU
"""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.errors.errores_tercero import (
    TerceroContratoInactiveError,
    TerceroContratoInvalidDataError,
    TerceroContratoNotFoundError,
)
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import TerceroContrato
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoEstadoEdicionCerradaError,
    DocumentoNotFoundError,
    DocumentoPermissionError,
)
from ewoa.inventory.errors.errores_documento_item import DocumentoItemAiuError
from ewoa.inventory.models.documentos import DocumentoItem, EstadoEdicionChoices
from ewoa.inventory.models.productos import AIUComponenteChoices
from ewoa.inventory.services.documento_aiu_services import DocumentoAiuService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

User = get_user_model()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoAiuServiceRegistrar:
    """Pruebas unitarias para DocumentoAiuService.registrar_aiu"""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos para modificar documentos"""
        user = User.objects.create_user(
            username="testuser_aiu",
            email="test_aiu@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["change_documento", "view_documento"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        # Asignar bodega al usuario
        user.bodega = BodegaFactory(activo=True)
        user.save()
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos para modificar documentos"""
        return User.objects.create_user(
            username="testuser_no_perm_aiu",
            email="test_no_perm_aiu@example.com",
            password="testpass123",
        )

    def _create_documento_para_aiu(
        self,
        tercero=None,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        anulado=False,
        fecha=None,
    ):
        """Crear documento listo para registrar AIU"""
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            codigo="FV",
            descripcion="Factura de Venta",
            activo=True,
        )
        if not tercero:
            tercero = TerceroFactory(activo=True)

        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=estado_edicion,
            anulado=anulado,
            fecha=fecha or date(periodo.anio, periodo.mes, 15),
            tercero=tercero,
        )

        # Crear items con productos que suman para AIU
        bodega = BodegaFactory(activo=True)
        documento.prefijo = bodega.prefijo
        documento.save(update_fields=["prefijo"])
        producto_suma_aiu = ProductoFactory(
            activo=True, aiu_suma=True, aiu_componente=AIUComponenteChoices.Ninguno
        )
        centro_costo = CentroDeCostoFactory(activo=True)

        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto_suma_aiu,
            centro_costo=centro_costo,
            tercero=tercero,
            cantidad=Decimal("10"),
            precio_unitario=Decimal("10000.00"),
            tot_gran_total=Decimal("100000.00"),
        )
        documento.refresh_from_db()
        return documento

    def _create_contrato_valido(
        self,
        tercero,
        fecha_contrato=None,
        porcentaje_admin=Decimal("10"),
        porcentaje_imprevistos=Decimal("5"),
        porcentaje_utilidad=Decimal("15"),
        pactado_con_aiu=True,
        activo=True,
    ):
        """Crear contrato válido para AIU"""
        return TerceroContrato.objects.create(
            tercero=tercero,
            contrato="CONTRATO-001",
            fecha=fecha_contrato or date(2024, 1, 1),
            descripcion="Contrato de prueba",
            activo=activo,
            pactado_con_aiu=pactado_con_aiu,
            porcentaje_administracion=porcentaje_admin,
            porcentaje_imprevistos=porcentaje_imprevistos,
            porcentaje_utilidad=porcentaje_utilidad,
        )

    def _create_productos_aiu(self):
        """Crear productos para componentes AIU"""
        producto_admin = ProductoFactory(
            activo=True,
            aiu_componente=AIUComponenteChoices.Administracion,
            aiu_suma=False,
        )
        producto_imprevistos = ProductoFactory(
            activo=True,
            aiu_componente=AIUComponenteChoices.Imprevisto,
            aiu_suma=False,
        )
        producto_utilidad = ProductoFactory(
            activo=True,
            aiu_componente=AIUComponenteChoices.Utilidad,
            aiu_suma=False,
        )
        return producto_admin, producto_imprevistos, producto_utilidad

    def test_cuando_intenta_registrar_aiu_sin_permiso_entonces_lanza_error_permiso(
        self,
    ):
        """DOCINV_001 - Usuario sin permiso para registrar AIU"""
        user = self._create_user_without_permissions()
        documento = self._create_documento_para_aiu()
        contrato = self._create_contrato_valido(documento.tercero)

        with pytest.raises(DocumentoPermissionError):
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

    def test_cuando_registra_aiu_entonces_agrega_items_componentes_aiu_con_valores(
        self,
    ):
        """Cuando se registra AIU al documento entonces agrega los items componentes AIU con los valores."""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        item = documento.documentos_items.select_related("bodega").first()
        user.bodega = item.bodega
        user.save(update_fields=["bodega"])
        tercero = documento.tercero
        contrato = self._create_contrato_valido(
            tercero,
            porcentaje_admin=Decimal("10"),
            porcentaje_imprevistos=Decimal("5"),
            porcentaje_utilidad=Decimal("15"),
        )
        self._create_productos_aiu()

        resultado = DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        assert "message" in resultado
        assert "data" in resultado

        # Verificar que se crearon items AIU
        items_aiu = DocumentoItem.objects.filter(
            documento=documento,
            producto__aiu_componente__in=[
                AIUComponenteChoices.Administracion,
                AIUComponenteChoices.Imprevisto,
                AIUComponenteChoices.Utilidad,
            ],
        )
        assert items_aiu.count() == 3  # Admin, Imprevistos, Utilidad

        # Verificar que el documento tiene referencia al contrato
        documento.refresh_from_db()
        assert documento.contrato_id == contrato.id

    def test_cuando_registra_aiu_documento_inexistente_entonces_lanza_error_docinv_003(
        self,
    ):
        """DOCINV_003 - Documento no existe"""
        user = self._create_user_with_permissions()
        contrato = self._create_contrato_valido(TerceroFactory(activo=True))

        with pytest.raises(DocumentoNotFoundError):
            DocumentoAiuService.registrar_aiu(user, 99999, contrato.id)

    def test_cuando_registra_aiu_documento_anulado_entonces_lanza_error_docinv_010(
        self,
    ):
        """DOCINV_010 - Documento anulado"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu(anulado=True)
        contrato = self._create_contrato_valido(documento.tercero)

        with pytest.raises(DocumentoAnuladoError):
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

    def test_cuando_registra_aiu_documento_edicion_cerrada_entonces_lanza_error_docinv_008(
        self,
    ):
        """DOCINV_008 - Documento Cerrado"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu(
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA
        )
        contrato = self._create_contrato_valido(documento.tercero)

        with pytest.raises(DocumentoEstadoEdicionCerradaError):
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

    def test_cuando_registra_aiu_contrato_inexistente_entonces_lanza_error_tercon_003(
        self,
    ):
        """TERCON_003 - Contrato de tercero no existe"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()

        with pytest.raises(TerceroContratoNotFoundError):
            DocumentoAiuService.registrar_aiu(user, documento.id, 99999)

    def test_cuando_registra_aiu_contrato_inactivo_entonces_lanza_error_tercon_007(
        self,
    ):
        """TERCON_007 - Contrato inactivo"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        contrato = self._create_contrato_valido(documento.tercero, activo=False)

        with pytest.raises(TerceroContratoInactiveError):
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

    def test_cuando_registra_aiu_contrato_fecha_posterior_entonces_lanza_error_tercon_006(
        self,
    ):
        """TERCON_006 - fecha del contrato es posterior al documento"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu(fecha=date(2024, 1, 15))
        contrato = self._create_contrato_valido(
            documento.tercero, fecha_contrato=date(2024, 1, 20)
        )  # Fecha posterior

        with pytest.raises(TerceroContratoInvalidDataError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert "fecha del contrato es posterior" in str(error_message).lower()

    def test_cuando_registra_aiu_contrato_tercero_diferente_entonces_lanza_error_tercon_006(
        self,
    ):
        """TERCON_006 - Tercero del contrato y del documento no coinciden"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        tercero_diferente = TerceroFactory(activo=True)
        contrato = self._create_contrato_valido(tercero_diferente)

        with pytest.raises(TerceroContratoInvalidDataError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "tercero del contrato y del documento no coinciden"
            in str(error_message).lower()
        )

    def test_cuando_registra_aiu_contrato_no_pactado_aiu_entonces_lanza_error_tercon_006(
        self,
    ):
        """TERCON_006 - Contrato no definido para AIU"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        contrato = self._create_contrato_valido(
            documento.tercero, pactado_con_aiu=False
        )

        with pytest.raises(TerceroContratoInvalidDataError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert "contrato no definido para aiu" in str(error_message).lower()

    def test_cuando_registra_aiu_contrato_sin_porcentajes_entonces_lanza_error_tercon_006(
        self,
    ):
        """TERCON_006 - contrato sin porcentajes de AIU"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        contrato = self._create_contrato_valido(
            documento.tercero,
            porcentaje_admin=Decimal("0"),
            porcentaje_imprevistos=Decimal("0"),
            porcentaje_utilidad=Decimal("0"),
        )

        with pytest.raises(TerceroContratoInvalidDataError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert "contrato sin porcentajes de aiu" in str(error_message).lower()

    def test_cuando_registra_aiu_sin_items_suma_aiu_entonces_lanza_error_iteminv_006(
        self,
    ):
        """ITEMINV_006 - No hay items que sumen para calcular el valor de AIU"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 15),
            tercero=tercero,
        )

        # Crear item con producto que NO suma para AIU
        producto_no_suma = ProductoFactory(activo=True, aiu_suma=False)
        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            producto=producto_no_suma,
            cantidad=Decimal("10"),
            precio_unitario=Decimal("10000.00"),
            tot_gran_total=Decimal("100000.00"),
        )

        contrato = self._create_contrato_valido(tercero)

        with pytest.raises(DocumentoItemAiuError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "no hay productos que sumen para calcular el valor de aiu"
            in str(error_message).lower()
        )

    def test_cuando_registra_aiu_sin_producto_administracion_entonces_lanza_error_iteminv_006(
        self,
    ):
        """ITEMINV_006 - No existe un producto definido como componente de AIU Administración"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        contrato = self._create_contrato_valido(
            documento.tercero, porcentaje_admin=Decimal("10")
        )
        # Crear solo productos para Imprevistos y Utilidad, NO para Administración
        ProductoFactory(activo=True, aiu_componente=AIUComponenteChoices.Imprevisto)
        ProductoFactory(activo=True, aiu_componente=AIUComponenteChoices.Utilidad)

        with pytest.raises(DocumentoItemAiuError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "no existe un producto definido como componente de aiu administración"
            in str(error_message).lower()
        )

    def test_cuando_registra_aiu_sin_producto_imprevistos_entonces_lanza_error_iteminv_006(
        self,
    ):
        """ITEMINV_006 - No existe un producto definido como componente de AIU Imprevistos"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        contrato = self._create_contrato_valido(
            documento.tercero, porcentaje_imprevistos=Decimal("5")
        )
        # Crear solo productos para Administración y Utilidad, NO para Imprevistos
        ProductoFactory(activo=True, aiu_componente=AIUComponenteChoices.Administracion)
        ProductoFactory(activo=True, aiu_componente=AIUComponenteChoices.Utilidad)

        with pytest.raises(DocumentoItemAiuError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "no existe un producto definido como componente de aiu imprevistos"
            in str(error_message).lower()
        )

    def test_cuando_registra_aiu_sin_producto_utilidad_entonces_lanza_error_iteminv_006(
        self,
    ):
        """ITEMINV_006 - No existe un producto definido como componente de AIU Utilidad"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_para_aiu()
        contrato = self._create_contrato_valido(
            documento.tercero, porcentaje_utilidad=Decimal("15")
        )
        # Crear solo productos para Administración e Imprevistos, NO para Utilidad
        ProductoFactory(activo=True, aiu_componente=AIUComponenteChoices.Administracion)
        ProductoFactory(activo=True, aiu_componente=AIUComponenteChoices.Imprevisto)

        with pytest.raises(DocumentoItemAiuError) as exc_info:
            DocumentoAiuService.registrar_aiu(user, documento.id, contrato.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "no existe un producto definido como componente de aiu utilidad"
            in str(error_message).lower()
        )


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoAiuServiceEliminar:
    """Pruebas unitarias para DocumentoAiuService.eliminar_aiu"""

    def _create_user_with_permissions(self):
        """Crear usuario con permisos para modificar documentos"""
        user = User.objects.create_user(
            username="testuser_aiu_delete",
            email="test_aiu_delete@example.com",
            password="testpass123",
        )
        permissions = Permission.objects.filter(
            codename__in=["change_documento", "view_documento"],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        user.bodega = BodegaFactory(activo=True)
        user.save()
        return user

    def _create_user_without_permissions(self):
        """Crear usuario sin permisos para modificar documentos"""
        return User.objects.create_user(
            username="testuser_no_perm_aiu_delete",
            email="test_no_perm_aiu_delete@example.com",
            password="testpass123",
        )

    def _create_documento_con_aiu(self):
        """Crear documento con items AIU ya registrados"""
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 15),
            tercero=tercero,
        )

        # Crear productos AIU
        producto_admin = ProductoFactory(
            activo=True, aiu_componente=AIUComponenteChoices.Administracion
        )
        producto_utilidad = ProductoFactory(
            activo=True, aiu_componente=AIUComponenteChoices.Utilidad
        )

        # Crear items AIU
        bodega = BodegaFactory(activo=True)
        documento.prefijo = bodega.prefijo
        documento.save(update_fields=["prefijo"])
        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto_admin,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("10000.00"),
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=2,
            bodega=bodega,
            producto=producto_utilidad,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("15000.00"),
        )

        # Asignar contrato al documento
        contrato = TerceroContrato.objects.create(
            tercero=tercero,
            contrato="CONTRATO-001",
            fecha=date(2024, 1, 1),
            activo=True,
            pactado_con_aiu=True,
            porcentaje_administracion=Decimal("10"),
            porcentaje_utilidad=Decimal("15"),
        )
        documento.contrato = contrato
        documento.save()

        documento.refresh_from_db()
        return documento

    def test_cuando_intenta_eliminar_aiu_sin_permiso_entonces_lanza_error_permiso(
        self,
    ):
        """DOCINV_001 - Usuario sin permiso para eliminar AIU"""
        user = self._create_user_without_permissions()
        documento = self._create_documento_con_aiu()

        with pytest.raises(DocumentoPermissionError):
            DocumentoAiuService.eliminar_aiu(user, documento.id)

    def test_cuando_elimina_aiu_entonces_elimina_items_y_remueve_referencia_contrato(
        self,
    ):
        """Cuando se eliminar AIU al documento entonces elimina los items componentes AIU y remueve la referencia al contrato."""
        user = self._create_user_with_permissions()
        documento = self._create_documento_con_aiu()
        item = documento.documentos_items.select_related("bodega").first()
        user.bodega = item.bodega
        user.save(update_fields=["bodega"])

        # Verificar que existen items AIU antes de eliminar
        items_aiu_antes = DocumentoItem.objects.filter(
            documento=documento,
            producto__aiu_componente__in=[
                AIUComponenteChoices.Administracion,
                AIUComponenteChoices.Imprevisto,
                AIUComponenteChoices.Utilidad,
            ],
        )
        assert items_aiu_antes.count() == 2
        assert documento.contrato_id is not None

        resultado = DocumentoAiuService.eliminar_aiu(user, documento.id)

        assert "message" in resultado
        assert "data" in resultado

        # Verificar que se eliminaron los items AIU
        items_aiu_despues = DocumentoItem.objects.filter(
            documento=documento,
            producto__aiu_componente__in=[
                AIUComponenteChoices.Administracion,
                AIUComponenteChoices.Imprevisto,
                AIUComponenteChoices.Utilidad,
            ],
        )
        assert items_aiu_despues.count() == 0

        # Verificar que se removió la referencia al contrato
        documento.refresh_from_db()
        assert documento.contrato_id is None

    def test_cuando_elimina_aiu_documento_inexistente_entonces_lanza_error_docinv_003(
        self,
    ):
        """DOCINV_003 - Documento no existe"""
        user = self._create_user_with_permissions()

        with pytest.raises(DocumentoNotFoundError):
            DocumentoAiuService.eliminar_aiu(user, 99999)

    def test_cuando_elimina_aiu_documento_anulado_entonces_lanza_error_docinv_010(
        self,
    ):
        """DOCINV_010 - Documento anulado"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_con_aiu()
        documento.anulado = True
        documento.save()

        with pytest.raises(DocumentoAnuladoError):
            DocumentoAiuService.eliminar_aiu(user, documento.id)

    def test_cuando_elimina_aiu_documento_edicion_cerrada_entonces_lanza_error_docinv_008(
        self,
    ):
        """DOCINV_008 - Documento Cerrado"""
        user = self._create_user_with_permissions()
        documento = self._create_documento_con_aiu()
        documento.estado_edicion = EstadoEdicionChoices.EDICION_CERRADA
        documento.save()

        with pytest.raises(DocumentoEstadoEdicionCerradaError):
            DocumentoAiuService.eliminar_aiu(user, documento.id)

    def test_cuando_elimina_aiu_sin_items_aiu_entonces_lanza_error_iteminv_006(
        self,
    ):
        """ITEMINV_006 - No hay items de AIU en el documento"""
        user = self._create_user_with_permissions()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(activo=True)
        tercero = TerceroFactory(activo=True)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            estado_edicion=EstadoEdicionChoices.EN_EDICION,
            anulado=False,
            fecha=date(periodo.anio, periodo.mes, 15),
            tercero=tercero,
        )

        # Crear item normal (sin componente AIU)
        producto_normal = ProductoFactory(
            activo=True, aiu_componente=AIUComponenteChoices.Ninguno
        )
        DocumentoItemFactory(
            documento=documento,
            numero_item=1,
            producto=producto_normal,
            cantidad=Decimal("10"),
            precio_unitario=Decimal("10000.00"),
        )

        with pytest.raises(DocumentoItemAiuError) as exc_info:
            DocumentoAiuService.eliminar_aiu(user, documento.id)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert "no hay productos de aiu en el documento" in str(error_message).lower()
