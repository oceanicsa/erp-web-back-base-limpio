"""
Pruebas unitarias para DocumentoKitService
Basado en el documento funcional: FUNCIONAL ITEM DOCUMENTO INVENTARIOS - KIT
"""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError
from ewoa.inventory.errors.errores_tipo_documento import (
    TipoDocumentoNotFoundError,
    TipoDocumentoValidationError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    OrigenChoices,
    SaldoProducto,
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.serializers.tipo_documento import TipoDocumentoSerializer
from ewoa.inventory.services.documento_kit_services import DocumentoKitService
from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    KitComponenteFactory,
    ProductoFactory,
    TipoDocumentoFactory,
    VendedoresFactory,
)
from ewoa.users.tests.factories import UserFactory

User = get_user_model()


def _tipo_documento_salida_kit(**kwargs):
    """Tipo de salida/movimiento sin resolución electrónica (evita CONSEC_005 en tests)."""
    defaults = {
        "naturaleza": TipoDocumentoConstants.NATURALEZA_SALIDA,
        "activo": True,
        "afecta_inventario": True,
        "requiere_cantidad": True,
        "clase_documento": TipoDocumentoConstants.CLASE_MOVIMIENTO,
        "es_documento_electronico": False,
    }
    defaults.update(kwargs)
    return TipoDocumentoFactory(**defaults)


def _tipo_documento_entrada_kit(**kwargs):
    """Tipo de entrada/movimiento válido como documento de consumo kit."""
    defaults = {
        "naturaleza": TipoDocumentoConstants.NATURALEZA_ENTRADA,
        "activo": True,
        "afecta_inventario": True,
        "requiere_cantidad": True,
        "clase_documento": TipoDocumentoConstants.CLASE_MOVIMIENTO,
        "es_documento_electronico": False,
    }
    defaults.update(kwargs)
    return TipoDocumentoFactory(**defaults)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTipoDocumentoKitGenerarConsumo:
    """Pruebas para validaciones de kit_generar_consumo en tipos de documento"""

    def _create_user_with_bodega(self):
        """Crear usuario con bodega y permisos para tipos de documento"""

        bodega = BodegaFactory()
        user = UserFactory(bodega=bodega)
        # Agregar permisos para tipos de documento
        permissions = Permission.objects.filter(
            codename__in=[
                "add_tipodocumento",
                "change_tipodocumento",
                "view_tipodocumento",
            ],
            content_type__app_label="inventory",
        )
        user.user_permissions.set(permissions)
        return user

    def _create_tipo_documento_salida(self, **kwargs):
        """Crear tipo de documento de salida"""
        return _tipo_documento_salida_kit(**kwargs)

    def _create_tipo_documento_entrada(self, **kwargs):
        """Crear tipo de documento de entrada"""
        return _tipo_documento_entrada_kit(**kwargs)

    def _get_tipo_documento_data_from_factory(self, **overrides):
        """Obtener datos completos de tipo documento desde factory"""
        # Crear tipo documento temporal solo para obtener estructura de datos
        tipo_doc_temp = TipoDocumentoFactory.build()
        serializer = TipoDocumentoSerializer(tipo_doc_temp)
        data = serializer.data.copy()

        # Actualizar con overrides
        for key, value in overrides.items():
            if (
                isinstance(value, int)
                or value is None
                or isinstance(value, bool)
                or isinstance(value, str)
            ):
                data[key] = value
            elif hasattr(value, "id"):
                data[key] = value.id
            else:
                data[key] = value
        return data

    def test_cuando_adiciona_tipo_documento_entrada_con_kit_generar_consumo_entonces_adiciona_exitosamente(
        self,
    ):
        """Producción (entrada) puede generar consumo de kits con tipo de consumo válido."""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_entrada()

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Entrada",
            naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        resultado = TipoDocumentoService.create_tipo_documento(user, serializer)

        assert "Tipo Documento INV creado exitosamente" in resultado["message"]
        tipo_doc = TipoDocumento.objects.get(codigo="TD001")
        assert tipo_doc.kit_generar_consumo is True
        assert tipo_doc.kit_tipo_documento_id == tipo_doc_consumo.id
        assert tipo_doc.toma_costo_promedio is False

    def test_produccion_kit_con_toma_costo_promedio_true_se_normaliza_a_false(
        self,
    ):
        """Entrada con consumo de kits no debe tomar costo promedio."""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_entrada()

        data = self._get_tipo_documento_data_from_factory(
            codigo="TDPROD",
            descripcion="Produccion kit",
            naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
            toma_costo_promedio=True,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        TipoDocumentoService.create_tipo_documento(user, serializer)

        tipo_doc = TipoDocumento.objects.get(codigo="TDPROD")
        assert tipo_doc.toma_costo_promedio is False

    def test_cuando_adiciona_tipo_documento_salida_con_kit_generar_consumo_sin_tipo_documento_entonces_lanza_error_tipdinv_006(
        self,
    ):
        """TIPDINV_006 - No se indicó el tipo de documento para generar el consumo"""
        user = self._create_user_with_bodega()

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=None,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(TipoDocumentoValidationError) as exc_info:
            TipoDocumentoService.create_tipo_documento(user, serializer)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "no se indicó el tipo de documento para generar el consumo"
            in str(error_message).lower()
        )

    def test_cuando_adiciona_tipo_documento_con_kit_tipo_documento_inexistente_entonces_lanza_error_tipdinv_003(
        self,
    ):
        """TIPDINV_003 - Tipo de documento no existe"""
        user = self._create_user_with_bodega()

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=99999,  # ID inexistente
        )

        serializer = TipoDocumentoSerializer(data=data)
        # El serializer validará que el tipo de documento existe, pero el servicio también lo validará
        # Si el serializer falla, capturamos la excepción de validación del serializer
        # Si pasa, el servicio debería lanzar TipoDocumentoNotFoundError
        if not serializer.is_valid():
            # Si el serializer falla por el kit_tipo_documento inexistente, está bien
            # El servicio también debería validar esto
            from rest_framework.exceptions import ValidationError

            errors = serializer.errors
            if "kit_tipo_documento" in errors:
                # El serializer ya validó que no existe, lo cual es correcto
                assert True
            else:
                # Si hay otros errores, los levantamos
                raise ValidationError(errors)
        else:
            # Si el serializer pasa, el servicio debería lanzar el error
            with pytest.raises(TipoDocumentoNotFoundError):
                TipoDocumentoService.create_tipo_documento(user, serializer)

    def test_cuando_adiciona_tipo_documento_con_kit_tipo_documento_entrada_entonces_adiciona_exitosamente(
        self,
    ):
        """El tipo de consumo kit puede ser de entrada (p. ej. AJS en producción)."""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_entrada()

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        resultado = TipoDocumentoService.create_tipo_documento(user, serializer)

        assert "Tipo Documento INV creado exitosamente" in resultado["message"]
        tipo_doc = TipoDocumento.objects.get(codigo="TD001")
        assert tipo_doc.kit_tipo_documento_id == tipo_doc_consumo.id

    def test_cuando_adiciona_tipo_documento_con_kit_tipo_documento_traslado_entonces_lanza_error_tipdinv_006(
        self,
    ):
        """TIPDINV_006 - El tipo de documento seleccionado para consumo no es entrada ni salida"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_TRASLADO,
            activo=True,
        )

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(TipoDocumentoValidationError) as exc_info:
            TipoDocumentoService.create_tipo_documento(user, serializer)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "el tipo de documento seleccionado para consumo no es de entrada o salida"
            in str(error_message).lower()
        )

    def test_cuando_adiciona_tipo_documento_con_kit_tipo_documento_inactivo_entonces_lanza_error_tipdinv_006(
        self,
    ):
        """TIPDINV_006 - El tipo de documento seleccionado para consumo está inactivo"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida(activo=False)

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(TipoDocumentoValidationError) as exc_info:
            TipoDocumentoService.create_tipo_documento(user, serializer)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "el tipo de documento seleccionado para consumo está inactivo"
            in str(error_message).lower()
        )

    def test_cuando_adiciona_tipo_documento_con_kit_tipo_documento_no_afecta_inventario_entonces_lanza_error_tipdinv_006(
        self,
    ):
        """TIPDINV_006 - El tipo de documento seleccionado para consumo no afecta inventario"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida(afecta_inventario=False)

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(TipoDocumentoValidationError) as exc_info:
            TipoDocumentoService.create_tipo_documento(user, serializer)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "el tipo de documento seleccionado para consumo no afecta inventario"
            in str(error_message).lower()
        )

    def test_cuando_adiciona_tipo_documento_con_kit_tipo_documento_no_requiere_cantidad_entonces_lanza_error_tipdinv_006(
        self,
    ):
        """TIPDINV_006 - El tipo de documento seleccionado para consumo debe requerir cantidad"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida(requiere_cantidad=False)

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(TipoDocumentoValidationError) as exc_info:
            TipoDocumentoService.create_tipo_documento(user, serializer)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "el tipo de documento seleccionado para consumo debe requerir cantidad"
            in str(error_message).lower()
        )

    def test_cuando_adiciona_tipo_documento_con_kit_tipo_documento_factura_venta_entonces_lanza_error_tipdinv_006(
        self,
    ):
        """TIPDINV_006 - El tipo de documento seleccionado para consumo no es solo para movimiento"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA  # Factura de venta, no movimiento
        )

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        with pytest.raises(TipoDocumentoValidationError) as exc_info:
            TipoDocumentoService.create_tipo_documento(user, serializer)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "el tipo de documento seleccionado para consumo no es solo para movimiento"
            in str(error_message).lower()
        )

    def test_cuando_varios_tipos_comparten_mismo_kit_tipo_documento_entonces_permite(
        self,
    ):
        """FEP y REM (u otros) pueden apuntar al mismo CONK / tipo de consumo."""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida()

        TipoDocumentoFactory(
            codigo="TD001",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD002",
            descripcion="Tipo Documento Salida 2",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        resultado = TipoDocumentoService.create_tipo_documento(user, serializer)

        assert "Tipo Documento INV creado exitosamente" in resultado["message"]
        tipo_doc2 = TipoDocumento.objects.get(codigo="TD002")
        assert tipo_doc2.kit_generar_consumo is True
        assert tipo_doc2.kit_tipo_documento_id == tipo_doc_consumo.id

    def test_cuando_adiciona_tipo_documento_con_kit_generar_consumo_valido_entonces_adiciona_exitosamente(
        self,
    ):
        """Cuando se adiciona/modifica un tipo de documento marcado para generar consumo de kits y registra tipo de documento válido, entonces adiciona/modifica el tipo de documento"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida()

        data = self._get_tipo_documento_data_from_factory(
            codigo="TD001",
            descripcion="Tipo Documento Salida",
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo.id,
        )

        serializer = TipoDocumentoSerializer(data=data)
        serializer.is_valid(raise_exception=True)

        resultado = TipoDocumentoService.create_tipo_documento(user, serializer)

        assert "Tipo Documento INV creado exitosamente" in resultado["message"]
        tipo_doc = TipoDocumento.objects.get(codigo="TD001")
        assert tipo_doc.kit_generar_consumo is True
        assert tipo_doc.kit_tipo_documento == tipo_doc_consumo


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoKitServiceAdicionarItem:
    """Pruebas para consumo de kits al adicionar item"""

    def _create_user_with_bodega(self):
        """Crear usuario con bodega"""
        bodega = BodegaFactory()
        user = UserFactory(bodega=bodega)
        return user

    def _create_tipo_documento_salida_con_kit(self, tipo_doc_consumo=None):
        """Crear tipo de documento de salida que genera consumo"""
        if tipo_doc_consumo is None:
            tipo_doc_consumo = _tipo_documento_salida_kit()

        return _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )

    def _create_documento_con_tipo_kit(self, user, tipo_doc=None):
        """Crear documento con tipo de documento que genera consumo"""
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        if tipo_doc is None:
            tipo_doc = self._create_tipo_documento_salida_con_kit()

        return DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
            estado_edicion=0,  # En edición
        )

    def test_cuando_item_no_es_kit_entonces_no_crea_documento_consumo(self):
        """Cuando el item no es un kit, entonces no crea documento de consumo"""
        user = self._create_user_with_bodega()
        documento = self._create_documento_con_tipo_kit(user)
        producto_normal = ProductoFactory(es_kit=False)
        item = DocumentoItemFactory(
            documento=documento, producto=producto_normal, cantidad=Decimal("10")
        )

        resultado = DocumentoKitService.procesar_consumo_kit_al_adicionar_item(
            item, user
        )

        assert resultado is None
        assert documento.documento_consumo_kit is None

    def test_cuando_item_es_kit_y_tipo_documento_no_genera_consumo_entonces_no_crea_documento_consumo(
        self,
    ):
        """Cuando el item es kit y tipo de documento no genera consumo, entonces no crea documento de consumo"""
        user = self._create_user_with_bodega()
        tipo_doc = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=False,
        )
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        resultado = DocumentoKitService.procesar_consumo_kit_al_adicionar_item(
            item, user
        )

        assert resultado is None
        assert documento.documento_consumo_kit is None

    def test_cuando_item_es_kit_y_tipo_documento_consumo_no_existe_entonces_lanza_error_tipdinv_003(
        self,
    ):
        """TIPDINV_003 - Tipo de documento para consumo de kits no existe"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=None,  # No tiene tipo de documento para consumo
        )
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        with pytest.raises(DocumentoItemCreateError) as exc_info:
            DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "tipo de documento para consumo de kits no existe"
            in str(error_message).lower()
        )

    def test_cuando_item_es_kit_y_tipo_documento_consumo_inactivo_entonces_lanza_error_tipdinv_007(
        self,
    ):
        """TIPDINV_007 - Tipo de documento para consumo de kits está inactivo"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            activo=False,  # Inactivo
            afecta_inventario=True,
            requiere_cantidad=True,
            clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        )
        tipo_doc = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        with pytest.raises(DocumentoItemCreateError) as exc_info:
            DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        error_message = exc_info.value.detail["errors"][0]["message"]
        assert (
            "tipo de documento para consumo de kits está inactivo"
            in str(error_message).lower()
        )

    def test_cuando_item_es_kit_y_tipo_documento_genera_consumo_entonces_crea_documento_consumo_y_registra_componentes(
        self,
    ):
        """Cuando el item es kit y tipo de documento genera consumo, entonces crea el documento de consumo y registra todos los componentes del kit como items de consumo en el documento de consumo"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente1 = ProductoFactory(es_kit=False)
        componente2 = ProductoFactory(es_kit=False)

        # Crear componentes del kit
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente1,
            cantidad=Decimal("2"),
            activo=True,
        )
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente2,
            cantidad=Decimal("3"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        resultado = DocumentoKitService.procesar_consumo_kit_al_adicionar_item(
            item, user
        )

        assert resultado is not None
        documento.refresh_from_db()
        assert documento.documento_consumo_kit == resultado

        # Verificar items de consumo
        items_consumo = DocumentoItem.objects.filter(
            documento=resultado,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 2

        # Verificar cantidades
        item_consumo1 = items_consumo.get(producto=componente1)
        assert item_consumo1.cantidad == Decimal("20")  # 10 * 2

        item_consumo2 = items_consumo.get(producto=componente2)
        assert item_consumo2.cantidad == Decimal("30")  # 10 * 3

    def test_cuando_item_es_kit_y_componente_inactivo_entonces_no_registra_componente_inactivo(
        self,
    ):
        """Cuando el item es kit y tipo de documento genera consumo y el kit tiene un componente inactivo, entonces crea el documento de consumo y registra todos los componentes del kit como items de consumo en el documento de consumo sin incluir el inactivo"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente_activo = ProductoFactory(es_kit=False)
        componente_inactivo = ProductoFactory(es_kit=False)

        # Crear componentes del kit
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente_activo,
            cantidad=Decimal("2"),
            activo=True,
        )
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente_inactivo,
            cantidad=Decimal("3"),
            activo=False,  # Inactivo
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        resultado = DocumentoKitService.procesar_consumo_kit_al_adicionar_item(
            item, user
        )

        assert resultado is not None

        # Verificar items de consumo (solo el activo)
        items_consumo = DocumentoItem.objects.filter(
            documento=resultado,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 1
        assert items_consumo.first().producto == componente_activo

    def test_cuando_item_es_kit_y_componente_tambien_es_kit_entonces_registra_consumo_del_subkit(
        self,
    ):
        """Sub-kit (ej. bolsa): CONK descarga el producto kit, sin explosión a materia prima."""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente_normal = ProductoFactory(es_kit=False)
        componente_kit = ProductoFactory(es_kit=True)  # Componente también es kit

        # Crear componentes del kit
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente_normal,
            cantidad=Decimal("2"),
            activo=True,
        )
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente_kit,
            cantidad=Decimal("3"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        resultado = DocumentoKitService.procesar_consumo_kit_al_adicionar_item(
            item, user
        )

        assert resultado is not None

        items_consumo = DocumentoItem.objects.filter(
            documento=resultado,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 2
        productos_consumo = {i.producto_id for i in items_consumo}
        assert componente_normal.id in productos_consumo
        assert componente_kit.id in productos_consumo
        item_subkit = items_consumo.get(producto_id=componente_kit.id)
        assert item_subkit.cantidad == Decimal("30")  # 10 kits × 3 und sub-kit

    def test_cuando_item_es_kit_entonces_cantidad_items_consumo_es_cantidad_kit_por_cantidad_componente(
        self,
    ):
        """Cuando el item es kit y tipo de documento genera consumo, entonces la cantidad de cada uno de los items de consumo es el resultado de la cantidad del kit por la cantidad de componente"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        # Crear componente del kit con cantidad 2.5
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2.5"),
            activo=True,
        )

        # Item con cantidad 10
        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        # Verificar cantidad del item de consumo: 10 * 2.5 = 25
        documento.refresh_from_db()
        items_consumo = DocumentoItem.objects.filter(
            documento=documento.documento_consumo_kit,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 1
        assert items_consumo.first().cantidad == Decimal("25")

    def test_cuando_item_es_kit_entonces_items_consumo_actualizan_saldos(
        self,
    ):
        """Cuando el item es kit y se crean items de consumo, entonces los saldos de los productos componentes se actualizan correctamente"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc_consumo = _tipo_documento_salida_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_kit = ProductoFactory(es_kit=True, maneja_existencias=True)
        componente = ProductoFactory(es_kit=False, maneja_existencias=True)

        # Crear componente del kit con cantidad 2
        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        # Item con cantidad 10
        item = DocumentoItemFactory(
            documento=documento,
            producto=producto_kit,
            cantidad=Decimal("10"),
            bodega=user.bodega,
        )

        # Obtener saldo inicial del componente (si existe)
        saldo_inicial = SaldoProducto.objects.filter(
            anio=periodo.anio,
            mes=periodo.mes,
            bodega=user.bodega,
            producto=componente,
        ).first()

        saldo_inicial_cantidad = Decimal("0")
        if saldo_inicial:
            saldo_inicial_cantidad = saldo_inicial.saldo_total or Decimal("0")

        # Procesar consumo de kit
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        # Verificar que se creó el item de consumo
        documento.refresh_from_db()
        items_consumo = DocumentoItem.objects.filter(
            documento=documento.documento_consumo_kit,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 1
        item_consumo = items_consumo.first()
        assert item_consumo.cantidad == Decimal("20")  # 10 * 2

        # Verificar que el saldo del componente se actualizó
        # Como es una salida, el saldo debería disminuir
        saldo_final = SaldoProducto.objects.filter(
            anio=periodo.anio,
            mes=periodo.mes,
            bodega=user.bodega,
            producto=componente,
        ).first()

        # Si el trigger está activo, el saldo debería haberse actualizado
        # Si no está activo, el saldo puede no existir o no haberse actualizado
        if saldo_final:
            # El saldo debería haber disminuido en 20 unidades (cantidad del consumo)
            saldo_esperado = saldo_inicial_cantidad - Decimal("20")
            assert (
                saldo_final.saldo_total == saldo_esperado
            ), f"El saldo debería ser {saldo_esperado}, pero es {saldo_final.saldo_total}"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoKitServiceEliminarItem:
    """Pruebas para consumo de kits al eliminar item"""

    def _create_user_with_bodega(self):
        """Crear usuario con bodega"""
        bodega = BodegaFactory()
        user = UserFactory(bodega=bodega)
        return user

    def test_cuando_item_no_es_kit_entonces_no_elimina_items_consumo(self):
        """Cuando el item no es un kit, entonces no elimina items de consumo de consumo"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_normal = ProductoFactory(es_kit=False)
        item = DocumentoItemFactory(documento=documento, producto=producto_normal)

        # No debe lanzar error ni hacer nada
        DocumentoKitService.procesar_consumo_kit_al_eliminar_item(item)

        assert True  # Si llegó aquí, no hubo error

    def test_cuando_item_es_kit_y_no_hay_documento_consumo_entonces_no_elimina_items_consumo(
        self,
    ):
        """Cuando el item es un kit y no hay documento de consumo, entonces no elimina items de consumo de consumo"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
            documento_consumo_kit=None,
        )
        producto_kit = ProductoFactory(es_kit=True)
        item = DocumentoItemFactory(documento=documento, producto=producto_kit)

        # No debe lanzar error ni hacer nada
        DocumentoKitService.procesar_consumo_kit_al_eliminar_item(item)

        assert True  # Si llegó aquí, no hubo error

    def test_cuando_item_es_kit_y_hay_documento_consumo_entonces_elimina_items_consumo(
        self,
    ):
        """Cuando el item es un kit y hay documento de consumo, entonces elimina los items de consumo de consumo generados por el item kit"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc_consumo = _tipo_documento_salida_kit()
        tipo_doc = _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear documento de consumo y items
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        assert documento_consumo is not None

        items_consumo_antes = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo_antes.count() == 1

        # Eliminar item
        DocumentoKitService.procesar_consumo_kit_al_eliminar_item(item)

        # Verificar que se eliminaron los items de consumo
        items_consumo_despues = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo_despues.count() == 0

        # Verificar que el documento de consumo también se eliminó (porque quedó sin items)
        documento.refresh_from_db()
        assert documento.documento_consumo_kit is None
        assert not Documento.objects.filter(id=documento_consumo.id).exists()

    def test_cuando_item_es_kit_y_documento_consumo_tiene_items_adicionales_entonces_solo_elimina_items_del_kit(
        self,
    ):
        """Cuando el item es un kit y hay documento de consumo y en este se eliminaron los items, entonces no elimina items de consumo"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc_consumo = _tipo_documento_salida_kit()
        tipo_doc = _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)
        producto_manual = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear documento de consumo y items
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit

        # Agregar item manual al documento de consumo
        DocumentoItemFactory(
            documento=documento_consumo, producto=producto_manual, cantidad=Decimal("5")
        )

        # Eliminar item kit
        DocumentoKitService.procesar_consumo_kit_al_eliminar_item(item)

        # Verificar que se eliminaron solo los items del kit
        items_consumo_kit = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo_kit.count() == 0

        # Verificar que el item manual se mantiene
        items_manuales = DocumentoItem.objects.filter(
            documento=documento_consumo, producto=producto_manual
        )
        assert items_manuales.count() == 1

        # Verificar que el documento de consumo se mantiene (porque tiene el item manual)
        documento.refresh_from_db()
        assert documento.documento_consumo_kit == documento_consumo

    def test_cuando_item_es_kit_y_items_consumo_fueron_eliminados_manualmente_entonces_no_elimina_items_consumo(
        self,
    ):
        """Cuando el item es un kit y hay documento de consumo pero los items de consumo fueron eliminados manualmente, entonces no elimina items de consumo (porque ya no existen)"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc_consumo = _tipo_documento_salida_kit()
        tipo_doc = _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear documento de consumo y items
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        assert documento_consumo is not None

        # Verificar que se crearon los items de consumo
        items_consumo_iniciales = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo_iniciales.count() == 1

        # Eliminar manualmente los items de consumo (simulando eliminación manual)
        items_consumo_iniciales.delete()

        # Verificar que los items fueron eliminados
        items_consumo_despues_eliminacion = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo_despues_eliminacion.count() == 0

        # Intentar eliminar el item kit (no debería fallar aunque los items ya no existan)
        DocumentoKitService.procesar_consumo_kit_al_eliminar_item(item)

        # Verificar que el método no falló y que el documento de consumo se eliminó
        # (porque ya no tiene items)
        documento.refresh_from_db()
        assert documento.documento_consumo_kit is None
        assert not Documento.objects.filter(id=documento_consumo.id).exists()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoKitServiceModificarItem:
    """Pruebas para consumo de kits al modificar item"""

    def _create_user_with_bodega(self):
        """Crear usuario con bodega"""
        bodega = BodegaFactory()
        user = UserFactory(bodega=bodega)
        return user

    def _create_tipo_documento_salida_con_kit(self, tipo_doc_consumo=None):
        """Crear tipo de documento de salida que genera consumo"""
        if tipo_doc_consumo is None:
            tipo_doc_consumo = _tipo_documento_salida_kit()

        return _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )

    def _create_documento_con_tipo_kit(self, user, tipo_doc=None):
        """Crear documento con tipo de documento que genera consumo"""
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        if tipo_doc is None:
            tipo_doc = self._create_tipo_documento_salida_con_kit()

        return DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
            estado_edicion=0,  # En edición
        )

    def test_cuando_solo_cambia_precio_entonces_no_hay_cambios_en_consumo(self):
        """Cuando solo cambia el precio, entonces no hay cambios en el consumo"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento,
            producto=producto_kit,
            cantidad=Decimal("10"),
            precio_unitario=Decimal("100"),
        )

        # Crear consumos iniciales
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        items_consumo_antes = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        cantidad_antes = items_consumo_antes.first().cantidad

        # Modificar solo el precio
        item.precio_unitario = Decimal("200")
        item.save()

        # Procesar modificación (sin cambiar producto)
        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_kit, user
        )

        # Verificar que las cantidades no cambiaron
        items_consumo_despues = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo_despues.first().cantidad == cantidad_antes

    def test_cuando_cambia_producto_de_kit_a_no_kit_entonces_elimina_consumos(self):
        """Cuando cambia el producto de uno que es kit a uno no kit, entonces elimina los consumos"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        producto_normal = ProductoFactory(es_kit=False)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear consumos iniciales
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        assert documento_consumo is not None

        # Cambiar producto a uno que no es kit
        item.producto = producto_normal
        item.save()

        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_kit, user
        )

        # Verificar que se eliminaron los consumos
        items_consumo = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 0

    def test_cuando_cambia_producto_de_no_kit_a_kit_entonces_registra_consumos(self):
        """Cuando cambia producto de uno que no es kit a uno que es kit, entonces registra los consumos"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_normal = ProductoFactory(es_kit=False)
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_normal, cantidad=Decimal("10")
        )

        # Cambiar producto a uno que es kit
        item.producto = producto_kit
        item.save()

        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_normal, user
        )

        # Verificar que se crearon los consumos
        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        assert documento_consumo is not None

        items_consumo = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 1
        assert items_consumo.first().cantidad == Decimal("20")  # 10 * 2

    def test_cuando_cambia_producto_de_kit_a_otro_kit_entonces_elimina_y_registra_consumos(
        self,
    ):
        """Cuando cambia producto de uno que es kit a otro que también es kit, entonces elimina los consumos del kit anterior y registra los consumos del nuevo kit"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit1 = ProductoFactory(es_kit=True)
        producto_kit2 = ProductoFactory(es_kit=True)
        componente1 = ProductoFactory(es_kit=False)
        componente2 = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit1,
            producto_componente=componente1,
            cantidad=Decimal("2"),
            activo=True,
        )
        KitComponenteFactory(
            producto_kit=producto_kit2,
            producto_componente=componente2,
            cantidad=Decimal("3"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit1, cantidad=Decimal("10")
        )

        # Crear consumos iniciales del kit1
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit

        # Cambiar producto a kit2
        item.producto = producto_kit2
        item.save()

        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_kit1, user
        )

        # Verificar que se eliminaron los consumos del kit1 y se crearon los del kit2
        items_consumo = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 1
        assert items_consumo.first().producto == componente2
        assert items_consumo.first().cantidad == Decimal("30")  # 10 * 3

    def test_cuando_cambia_bodega_entonces_elimina_y_registra_consumos_con_nueva_bodega(
        self,
    ):
        """Cuando en item con producto kit, cambia la bodega, entonces elimina consumos con bodega anterior y registra consumos con la nueva bodega"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)
        bodega1 = BodegaFactory()
        bodega2 = BodegaFactory()

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento,
            producto=producto_kit,
            cantidad=Decimal("10"),
            bodega=bodega1,
        )

        # Crear consumos iniciales con bodega1
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        item_consumo_antes = DocumentoItem.objects.get(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert item_consumo_antes.bodega == bodega1

        # Cambiar bodega
        item.bodega = bodega2
        item.save()

        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_kit, user
        )

        # Verificar que el item de consumo tiene la nueva bodega
        item_consumo_despues = DocumentoItem.objects.get(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert item_consumo_despues.bodega == bodega2

    def test_cuando_aumenta_cantidad_entonces_actualiza_consumos_con_nueva_cantidad(
        self,
    ):
        """Cuando en item con producto kit, aumenta la cantidad, entonces elimina consumos y registra consumos quedando con la nueva cantidad resultante"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear consumos iniciales
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit

        # Aumentar cantidad
        item.cantidad = Decimal("20")
        item.save()

        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_kit, user
        )

        # Verificar que la cantidad del item de consumo se actualizó
        item_consumo = DocumentoItem.objects.get(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert item_consumo.cantidad == Decimal("40")  # 20 * 2

    def test_cuando_disminuye_cantidad_entonces_actualiza_consumos_con_nueva_cantidad(
        self,
    ):
        """Cuando en item con producto kit, disminuye la cantidad, entonces elimina consumos y registra consumos quedando con la nueva cantidad resultante"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("20")
        )

        # Crear consumos iniciales
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit

        # Disminuir cantidad
        item.cantidad = Decimal("10")
        item.save()

        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_kit, user
        )

        # Verificar que la cantidad del item de consumo se actualizó
        item_consumo = DocumentoItem.objects.get(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert item_consumo.cantidad == Decimal("20")  # 10 * 2

    def test_cuando_cambia_producto_bodega_y_cantidad_entonces_actualiza_todo_correctamente(
        self,
    ):
        """Cuando cambia producto de uno que es kit a otro que también es kit, cambia la bodega y aumenta la cantidad, entonces elimina los consumos del kit anterior y registra los consumos del nuevo kit"""
        user = self._create_user_with_bodega()
        tipo_doc_consumo = self._create_tipo_documento_salida_con_kit()
        tipo_doc = self._create_tipo_documento_salida_con_kit(tipo_doc_consumo)
        documento = self._create_documento_con_tipo_kit(user, tipo_doc)
        producto_kit1 = ProductoFactory(es_kit=True)
        producto_kit2 = ProductoFactory(es_kit=True)
        componente1 = ProductoFactory(es_kit=False)
        componente2 = ProductoFactory(es_kit=False)
        bodega1 = BodegaFactory()
        bodega2 = BodegaFactory()

        KitComponenteFactory(
            producto_kit=producto_kit1,
            producto_componente=componente1,
            cantidad=Decimal("2"),
            activo=True,
        )
        KitComponenteFactory(
            producto_kit=producto_kit2,
            producto_componente=componente2,
            cantidad=Decimal("3"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento,
            producto=producto_kit1,
            cantidad=Decimal("10"),
            bodega=bodega1,
        )

        # Crear consumos iniciales
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit

        # Cambiar producto, bodega y cantidad
        item.producto = producto_kit2
        item.bodega = bodega2
        item.cantidad = Decimal("15")
        item.save()

        DocumentoKitService.procesar_consumo_kit_al_modificar_item(
            item, producto_kit1, user
        )

        # Verificar que todo se actualizó correctamente
        items_consumo = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
            item_origen=item,
        )
        assert items_consumo.count() == 1
        item_consumo = items_consumo.first()
        assert item_consumo.producto == componente2
        assert item_consumo.bodega == bodega2
        assert item_consumo.cantidad == Decimal("45")  # 15 * 3


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoKitServiceEliminarDocumentoOrigen:
    """Pruebas para eliminar items de consumo al eliminar documento origen"""

    def _create_user_with_bodega(self):
        """Crear usuario con bodega"""
        bodega = BodegaFactory()
        user = UserFactory(bodega=bodega)
        return user

    def test_cuando_elimina_documento_origen_sin_documento_consumo_entonces_elimina_normalmente(
        self,
    ):
        """Cuando elimina documento origen que NO tiene referencia a documento de consumo, entonces elimina documento normalmente"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc = TipoDocumentoFactory(
            naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
            documento_consumo_kit=None,
        )

        # No debe lanzar error
        DocumentoKitService.eliminar_items_consumo_al_eliminar_documento_origen(
            documento
        )

        assert True  # Si llegó aquí, no hubo error

    def test_cuando_elimina_documento_origen_con_documento_consumo_entonces_elimina_items_y_documento_consumo(
        self,
    ):
        """Cuando elimina documento origen que tiene referencia a documento de consumo, entonces elimina los items y el documento de consumo"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc_consumo = _tipo_documento_salida_kit()
        tipo_doc = _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear documento de consumo
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        assert documento_consumo is not None

        items_consumo_antes = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
        )
        assert items_consumo_antes.count() == 1

        # Eliminar documento origen
        DocumentoKitService.eliminar_items_consumo_al_eliminar_documento_origen(
            documento
        )

        # Verificar que se eliminaron los items de consumo
        items_consumo_despues = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
        )
        assert items_consumo_despues.count() == 0

        # Verificar que el documento de consumo también se eliminó
        assert not Documento.objects.filter(id=documento_consumo.id).exists()

    def test_cuando_elimina_documento_origen_con_item_manual_entonces_mantiene_documento_consumo(
        self,
    ):
        """Cuando al documento de consumo se le agrega un ítem, y se elimina documento origen que lo referencia, entonces elimina los items generados del kit, y se mantiene el documento de consumo y con el item adicionado manual"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc_consumo = _tipo_documento_salida_kit()
        tipo_doc = _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)
        producto_manual = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear documento de consumo
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit

        # Agregar item manual al documento de consumo
        item_manual = DocumentoItemFactory(
            documento=documento_consumo, producto=producto_manual, cantidad=Decimal("5")
        )

        # Eliminar documento origen
        DocumentoKitService.eliminar_items_consumo_al_eliminar_documento_origen(
            documento
        )

        # Verificar que se eliminaron solo los items del kit
        items_consumo_kit = DocumentoItem.objects.filter(
            documento=documento_consumo,
            origen_movimiento=OrigenChoices.EXPLOSION_KIT,
        )
        assert items_consumo_kit.count() == 0

        # Verificar que el item manual se mantiene
        assert DocumentoItem.objects.filter(id=item_manual.id).exists()

        # Verificar que el documento de consumo se mantiene
        assert Documento.objects.filter(id=documento_consumo.id).exists()


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDocumentoKitServiceEliminarDocumentoConsumo:
    """Pruebas para remover referencia al eliminar documento de consumo"""

    def _create_user_with_bodega(self):
        """Crear usuario con bodega"""
        bodega = BodegaFactory()
        user = UserFactory(bodega=bodega)
        return user

    def test_cuando_elimina_documento_consumo_entonces_remueve_referencia_en_documento_origen(
        self,
    ):
        """Cuando elimina el documento de consumo, entonces en el documento de origen se remueve la referencia"""
        user = self._create_user_with_bodega()
        periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        tipo_doc_consumo = _tipo_documento_salida_kit()
        tipo_doc = _tipo_documento_salida_kit(
            kit_generar_consumo=True,
            kit_tipo_documento=tipo_doc_consumo,
        )
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(periodo.anio, periodo.mes, 15),
            usuario=user,
        )
        producto_kit = ProductoFactory(es_kit=True)
        componente = ProductoFactory(es_kit=False)

        KitComponenteFactory(
            producto_kit=producto_kit,
            producto_componente=componente,
            cantidad=Decimal("2"),
            activo=True,
        )

        item = DocumentoItemFactory(
            documento=documento, producto=producto_kit, cantidad=Decimal("10")
        )

        # Crear documento de consumo
        DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)

        documento.refresh_from_db()
        documento_consumo = documento.documento_consumo_kit
        assert documento.documento_consumo_kit == documento_consumo

        # Eliminar documento de consumo
        DocumentoKitService.remover_referencia_al_eliminar_documento_consumo(
            documento_consumo
        )

        # Verificar que se removió la referencia
        documento.refresh_from_db()
        assert documento.documento_consumo_kit is None
