"""
Pruebas unitarias para el modelo DocumentoItem.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ForeignKeyMixin,
    ModelMetaMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
)
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    ProductoFactory,
    TerceroFactory,
)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestDocumentoItem(
    TimestampsMixin,
    ForeignKeyMixin,
    UniqueTogetherMixin,
    ModelMetaMixin,
):
    """Pruebas para el modelo DocumentoItem."""

    model_class = DocumentoItem
    expected_verbose_name = "documento item"
    expected_verbose_name_plural = "documentos items"
    expected_ordering = ["numero_item"]

    # Para ForeignKeyMixin - documento es la FK principal
    related_factory = DocumentoFactory
    foreign_key_field = "documento"
    related_name = "documentos_items"

    # Para UniqueTogetherMixin
    def unique_together_data(self):
        """Método para datos de unique_together."""
        documento = DocumentoFactory()
        return {
            "numero_item": 1,
            "documento": documento,
        }

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba con documento requerido."""
        if "documento" not in kwargs:
            documento_existente = Documento.objects.first()
            if documento_existente:
                kwargs["documento"] = documento_existente
            else:
                kwargs["documento"] = DocumentoFactory()
        return DocumentoItemFactory(**kwargs)

    @pytest.fixture
    def documento(self):
        """Fixture para crear un documento de prueba."""
        return DocumentoFactory()

    @pytest.fixture
    def documento_item(self, documento):
        """Fixture para crear un documento item de prueba."""
        item = DocumentoItemFactory(documento=documento)
        yield item
        # Limpiar logs después del test
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM ine_saldo_producto_log WHERE documento_item_id = %s",
                [item.id],
            )

    @pytest.mark.field
    def test_documento_item_creation(self):
        """Test: Crear DocumentoItem con factory"""
        documento_item = DocumentoItemFactory()
        assert documento_item.id is not None
        assert documento_item.numero_item > 0
        assert documento_item.cantidad > 0
        assert documento_item.costo_unitario > 0
        assert documento_item.precio_unitario > 0

    @pytest.mark.method
    def test_str_representation(self, documento_item):
        """Test: Representación string de DocumentoItem"""
        expected_str = (
            f"Item {documento_item.numero_item} - {documento_item.producto.descripcion}"
        )
        assert str(documento_item) == expected_str

    @pytest.mark.method
    def test_repr_representation(self, documento_item):
        """Test: Representación repr de DocumentoItem"""
        expected_repr = f"DocumentoItem(id={documento_item.id}, documento={documento_item.documento.tipo_de_documento.codigo} - {documento_item.documento.prefijo} - {documento_item.documento.numero_documento}, numero_item={documento_item.numero_item})"
        assert repr(documento_item) == expected_repr

    @pytest.mark.property
    def test_display_name_property(self, documento_item):
        """Test: Propiedad display_name de DocumentoItem"""
        expected_display = (
            f"Item {documento_item.numero_item} - {documento_item.producto.descripcion}"
        )
        assert documento_item.display_name == expected_display

    @pytest.mark.relationship
    def test_documento_on_delete_cascade(self, documento_item):
        """Test: Comportamiento on_delete=CASCADE para documento"""
        # Limpiar logs de saldos que puedan referenciar este item antes de eliminar
        # Los logs tienen SET_NULL pero PostgreSQL verifica constraints antes de aplicar SET_NULL
        from django.db import connection

        # Eliminar logs directamente en la BD para evitar problemas de constraints
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM ine_saldo_producto_log WHERE documento_item_id = %s",
                [documento_item.id],
            )

        documento_id = documento_item.documento.id
        documento_item.documento.delete()

        # Verificar que el DocumentoItem también se eliminó
        with pytest.raises(DocumentoItem.DoesNotExist):
            DocumentoItem.objects.get(id=documento_item.id)

    @pytest.mark.relationship
    def test_bodega_foreign_key(self, documento_item):
        """Test: Relación ForeignKey con Bodega"""
        bodega = BodegaFactory()
        documento_item = DocumentoItemFactory(bodega=bodega)
        assert documento_item.bodega == bodega
        assert hasattr(documento_item.bodega, "descripcion")

    @pytest.mark.relationship
    def test_bodega_on_delete_restrict(self, documento_item):
        """Test: Comportamiento on_delete=RESTRICT para bodega"""
        bodega = documento_item.bodega

        # Intentar eliminar la bodega debe fallar
        with pytest.raises(Exception):  # RestrictedError
            bodega.delete()

    @pytest.mark.relationship
    def test_producto_foreign_key(self, documento_item):
        """Test: Relación ForeignKey con Producto"""
        producto = ProductoFactory()
        documento_item = DocumentoItemFactory(producto=producto)
        assert documento_item.producto == producto
        assert hasattr(documento_item.producto, "descripcion")

    @pytest.mark.relationship
    def test_producto_on_delete_restrict(self, documento_item):
        """Test: Comportamiento on_delete=RESTRICT para producto"""
        producto = documento_item.producto

        # Intentar eliminar el producto debe fallar
        with pytest.raises(Exception):  # RestrictedError
            producto.delete()

    @pytest.mark.relationship
    def test_centro_costo_optional_foreign_key(self, documento_item):
        """Test: Relación ForeignKey opcional con CentroDeCosto"""
        # Con centro de costo
        centro_costo = CentroDeCostoFactory()
        documento_item = DocumentoItemFactory(centro_costo=centro_costo)
        assert documento_item.centro_costo == centro_costo
        assert hasattr(documento_item.centro_costo, "descripcion")

        # Sin centro de costo
        documento_item_sin_centro = DocumentoItemFactory(centro_costo=None)
        assert documento_item_sin_centro.centro_costo is None

    @pytest.mark.field
    def test_unique_together_constraint(self, documento):
        """Test: Constraint unique_together para documento y numero_item"""
        bodega = BodegaFactory()
        producto = ProductoFactory()

        # Crear primer item
        DocumentoItemFactory(
            documento=documento, numero_item=1, bodega=bodega, producto=producto
        )

        # Intentar crear segundo item con mismo documento y numero_item debe fallar
        with pytest.raises(IntegrityError):
            DocumentoItemFactory(
                documento=documento, numero_item=1, bodega=bodega, producto=producto
            )

    @pytest.mark.relationship
    def test_foreign_key_related_name(self, documento):
        """Test: related_name funciona correctamente para documento"""
        documento_item = DocumentoItemFactory(documento=documento)

        # Verificar que el related_name funciona
        items_desde_documento = documento.documentos_items.all()
        assert documento_item in items_desde_documento

    @pytest.mark.relationship
    def test_tercero_optional_foreign_key(self, documento_item):
        """Test: Relación ForeignKey opcional con Tercero"""
        # Con tercero
        tercero = TerceroFactory()
        documento_item = DocumentoItemFactory(tercero=tercero)
        assert documento_item.tercero == tercero
        assert hasattr(documento_item.tercero, "nombre_1")

        # Sin tercero
        documento_item_sin_tercero = DocumentoItemFactory(tercero=None)
        assert documento_item_sin_tercero.tercero is None

    @pytest.mark.field
    def test_cantidad_decimal_field(self, documento_item):
        """Test: Campo cantidad como DecimalField"""
        assert isinstance(documento_item.cantidad, Decimal)
        assert documento_item.cantidad > 0
        assert documento_item._meta.get_field("cantidad").max_digits == 20
        assert documento_item._meta.get_field("cantidad").decimal_places == 6

    @pytest.mark.field
    def test_cantidad_max_digits_validation(self, documento_item):
        """Test: Validación max_digits para cantidad"""
        # 20 dígitos totales: 14 enteros + 6 decimales
        valid_cantidad = Decimal("12345678901234.123456")
        documento_item.cantidad = valid_cantidad
        documento_item.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_cantidad_decimal_places_validation(self, documento_item):
        """Test: Validación decimal_places para cantidad"""
        # 6 decimales
        valid_cantidad = Decimal("123.123456")
        documento_item.cantidad = valid_cantidad
        documento_item.full_clean()  # No debe lanzar excepción

    @pytest.mark.field
    def test_costo_unitario_decimal_field(self, documento_item):
        """Test: Campo costo_unitario como DecimalField"""
        assert isinstance(documento_item.costo_unitario, Decimal)
        assert documento_item.costo_unitario > 0
        assert documento_item._meta.get_field("costo_unitario").max_digits == 18
        assert documento_item._meta.get_field("costo_unitario").decimal_places == 6

    @pytest.mark.field
    def test_precio_unitario_decimal_field(self, documento_item):
        """Test: Campo precio_unitario como DecimalField"""
        assert isinstance(documento_item.precio_unitario, Decimal)
        assert documento_item.precio_unitario > 0
        assert documento_item._meta.get_field("precio_unitario").max_digits == 18
        assert documento_item._meta.get_field("precio_unitario").decimal_places == 6

    @pytest.mark.relationship
    def test_impuesto_iva_optional_foreign_key(self, documento_item):
        """Test: Relación ForeignKey opcional con DianTarifaIva"""
        # Con impuesto IVA
        impuesto_iva = DianTarifaIvaFactory()
        documento_item = DocumentoItemFactory(impuesto_iva=impuesto_iva)
        assert documento_item.impuesto_iva == impuesto_iva
        assert hasattr(documento_item.impuesto_iva, "descripcion")

        # Sin impuesto IVA
        documento_item_sin_iva = DocumentoItemFactory(impuesto_iva=None)
        assert documento_item_sin_iva.impuesto_iva is None

    @pytest.mark.relationship
    def test_impuesto_inc_optional_foreign_key(self, documento_item):
        """Test: Relación ForeignKey opcional con DianTarifaInc"""
        # Con impuesto INC
        impuesto_inc = DianTarifaIncFactory()
        documento_item = DocumentoItemFactory(impuesto_inc=impuesto_inc)
        assert documento_item.impuesto_inc == impuesto_inc
        assert hasattr(documento_item.impuesto_inc, "descripcion")

        # Sin impuesto INC
        documento_item_sin_inc = DocumentoItemFactory(impuesto_inc=None)
        assert documento_item_sin_inc.impuesto_inc is None

    @pytest.mark.field
    def test_impuesto_iva_porcentaje_decimal_field(self, documento_item):
        """Test: Campo impuesto_iva_porcentaje como DecimalField"""
        assert isinstance(documento_item.impuesto_iva_porcentaje, Decimal)
        assert documento_item._meta.get_field("impuesto_iva_porcentaje").max_digits == 5
        assert (
            documento_item._meta.get_field("impuesto_iva_porcentaje").decimal_places
            == 2
        )

    @pytest.mark.field
    def test_impuesto_inc_porcentaje_decimal_field(self, documento_item):
        """Test: Campo impuesto_inc_porcentaje como DecimalField"""
        assert isinstance(documento_item.impuesto_inc_porcentaje, Decimal)
        assert documento_item._meta.get_field("impuesto_inc_porcentaje").max_digits == 5
        assert (
            documento_item._meta.get_field("impuesto_inc_porcentaje").decimal_places
            == 2
        )

    @pytest.mark.relationship
    def test_bodega_destino_optional_foreign_key(self, documento_item):
        """Test: Relación ForeignKey opcional con Bodega (destino)"""
        # Con bodega destino
        bodega_destino = BodegaFactory()
        documento_item = DocumentoItemFactory(bodega_destino=bodega_destino)
        assert documento_item.bodega_destino == bodega_destino
        assert hasattr(documento_item.bodega_destino, "descripcion")

        # Sin bodega destino
        documento_item_sin_destino = DocumentoItemFactory(bodega_destino=None)
        assert documento_item_sin_destino.bodega_destino is None

    @pytest.mark.field
    def test_traslado_costo_unitario_decimal_field(self, documento_item):
        """Test: Campo traslado_costo_unitario como DecimalField"""
        assert isinstance(documento_item.traslado_costo_unitario, Decimal)
        assert (
            documento_item._meta.get_field("traslado_costo_unitario").max_digits == 18
        )
        assert (
            documento_item._meta.get_field("traslado_costo_unitario").decimal_places
            == 6
        )

    @pytest.mark.field
    def test_traslado_costo_total_decimal_field(self, documento_item):
        """Test: Campo traslado_costo_total como DecimalField"""
        assert isinstance(documento_item.traslado_costo_total, Decimal)
        assert documento_item._meta.get_field("traslado_costo_total").max_digits == 20
        assert (
            documento_item._meta.get_field("traslado_costo_total").decimal_places == 6
        )

    @pytest.mark.field
    def test_tot_valor_total_decimal_field(self, documento_item):
        """Test: Campo tot_valor_total como DecimalField"""
        assert isinstance(documento_item.tot_valor_total, Decimal)
        assert documento_item._meta.get_field("tot_valor_total").max_digits == 20
        assert documento_item._meta.get_field("tot_valor_total").decimal_places == 6

    @pytest.mark.field
    def test_tot_gran_total_decimal_field(self, documento_item):
        """Test: Campo tot_gran_total como DecimalField"""
        assert isinstance(documento_item.tot_gran_total, Decimal)
        assert documento_item._meta.get_field("tot_gran_total").max_digits == 20
        assert documento_item._meta.get_field("tot_gran_total").decimal_places == 6

    @pytest.mark.field
    def test_observaciones_text_field(self, documento_item):
        """Test: Campo observaciones como TextField"""
        assert isinstance(documento_item.observaciones, str)
        assert len(documento_item.observaciones) > 0

    @pytest.mark.field
    def test_observaciones_optional(self, documento_item):
        """Test: Campo observaciones es opcional"""
        documento_item = DocumentoItemFactory(observaciones=None)
        assert documento_item.observaciones is None

    @pytest.mark.relationship
    def test_multiple_items_same_documento(self, documento):
        """Test: Múltiples items en el mismo documento con diferentes numero_item"""
        item1 = DocumentoItemFactory(documento=documento, numero_item=1)
        item2 = DocumentoItemFactory(documento=documento, numero_item=2)
        item3 = DocumentoItemFactory(documento=documento, numero_item=3)

        assert item1.documento == item2.documento == item3.documento
        assert item1.numero_item != item2.numero_item != item3.numero_item

    @pytest.mark.model
    def test_meta_ordering_by_numero_item(self, documento):
        """Test: Meta ordering por numero_item"""
        # Crear items en orden aleatorio
        item3 = DocumentoItemFactory(documento=documento, numero_item=3)
        item1 = DocumentoItemFactory(documento=documento, numero_item=1)
        item2 = DocumentoItemFactory(documento=documento, numero_item=2)

        # Obtener items ordenados
        items = DocumentoItem.objects.filter(documento=documento)
        assert list(items) == [item1, item2, item3]

    @pytest.mark.model
    def test_meta_indexes_on_documento(self, documento_item):
        """Test: Meta indexes en campo documento"""
        indexes = documento_item._meta.indexes

        # Verificar que existe un índice en documento
        documento_indexes = [idx for idx in indexes if "documento" in idx.fields]
        assert len(documento_indexes) > 0

    @pytest.mark.model
    def test_meta_db_table(self, documento_item):
        """Test: Meta db_table"""
        assert documento_item._meta.db_table == "inm_documento_item"

    @pytest.mark.relationship
    def test_related_name_bodegas_documentos_items(self, documento_item):
        """Test: related_name 'bodegas_documentos_items' en Bodega"""
        bodega = BodegaFactory()
        item1 = DocumentoItemFactory(bodega=bodega)
        item2 = DocumentoItemFactory(bodega=bodega)

        # Verificar que se puede acceder desde la bodega
        items_desde_bodega = bodega.bodegas_documentos_items.all()
        assert item1 in items_desde_bodega
        assert item2 in items_desde_bodega

    @pytest.mark.relationship
    def test_related_name_productos_documentos_items(self, documento_item):
        """Test: related_name 'productos_documentos_items' en Producto"""
        producto = ProductoFactory()
        item1 = DocumentoItemFactory(producto=producto)
        item2 = DocumentoItemFactory(producto=producto)

        # Verificar que se puede acceder desde el producto
        items_desde_producto = producto.productos_documentos_items.all()
        assert item1 in items_desde_producto
        assert item2 in items_desde_producto

    @pytest.mark.relationship
    def test_related_name_centros_costo_documentos_items(self, documento_item):
        """Test: related_name 'centros_costo_documentos_items' en CentroDeCosto"""
        centro_costo = CentroDeCostoFactory()
        item1 = DocumentoItemFactory(centro_costo=centro_costo)
        item2 = DocumentoItemFactory(centro_costo=centro_costo)

        # Verificar que se puede acceder desde el centro de costo
        items_desde_centro = centro_costo.centros_costo_documentos_items.all()
        assert item1 in items_desde_centro
        assert item2 in items_desde_centro

    @pytest.mark.relationship
    def test_related_name_terceros_documentos_items(self, documento_item):
        """Test: related_name 'terceros_documentos_items' en Tercero"""
        tercero = TerceroFactory()
        item1 = DocumentoItemFactory(tercero=tercero)
        item2 = DocumentoItemFactory(tercero=tercero)

        # Verificar que se puede acceder desde el tercero
        items_desde_tercero = tercero.terceros_documentos_items.all()
        assert item1 in items_desde_tercero
        assert item2 in items_desde_tercero

    @pytest.mark.relationship
    def test_related_name_impuestos_iva_documentos_items(self, documento_item):
        """Test: related_name 'impuestos_iva_documentos_items' en DianTarifaIva"""
        impuesto_iva = DianTarifaIvaFactory()
        item1 = DocumentoItemFactory(impuesto_iva=impuesto_iva)
        item2 = DocumentoItemFactory(impuesto_iva=impuesto_iva)

        # Verificar que se puede acceder desde el impuesto IVA
        items_desde_iva = impuesto_iva.impuestos_iva_documentos_items.all()
        assert item1 in items_desde_iva
        assert item2 in items_desde_iva

    @pytest.mark.relationship
    def test_related_name_impuestos_inc_documentos_items(self, documento_item):
        """Test: related_name 'impuestos_inc_documentos_items' en DianTarifaInc"""
        impuesto_inc = DianTarifaIncFactory()
        item1 = DocumentoItemFactory(impuesto_inc=impuesto_inc)
        item2 = DocumentoItemFactory(impuesto_inc=impuesto_inc)

        # Verificar que se puede acceder desde el impuesto INC
        items_desde_inc = impuesto_inc.impuestos_inc_documentos_items.all()
        assert item1 in items_desde_inc
        assert item2 in items_desde_inc

    @pytest.mark.relationship
    def test_related_name_bodegas_destino_documentos_items(self, documento_item):
        """Test: related_name 'bodegas_destino_documentos_items' en Bodega (destino)"""
        bodega_destino = BodegaFactory()
        item1 = DocumentoItemFactory(bodega_destino=bodega_destino)
        item2 = DocumentoItemFactory(bodega_destino=bodega_destino)

        # Verificar que se puede acceder desde la bodega destino
        items_desde_destino = bodega_destino.bodegas_destino_documentos_items.all()
        assert item1 in items_desde_destino
        assert item2 in items_desde_destino
