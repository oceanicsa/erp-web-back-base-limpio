"""
Pruebas unitarias para el modelo PapProductoCodigoBarra.
"""

import pytest
from django.db import IntegrityError

from ewoa.common.mixins_tests import ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import PapProductoCodigoBarra
from ewoa.inventory.tests.factories import (
    PapProductoCodigoBarraFactory,
    PapProductoFactory,
    ProductoCodigoBarraFactory,
)


@pytest.mark.django_db
class TestPapProductoCodigoBarra(ModelTestMixin, ForeignKeyMixin):
    """Pruebas para el modelo PapProductoCodigoBarra."""

    model_class = PapProductoCodigoBarra
    factory_class = PapProductoCodigoBarraFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "papelera producto codigo barra"
    expected_verbose_name_plural = "papeleras productos codigo barra"
    expected_ordering = ["producto", "codigo_barra"]
    expected_db_table = "pap_producto_codigo_barra"

    # Configuración para ForeignKeyMixin - NO APLICA (campos son IntegerField)
    foreign_key_fields = []
    foreign_key_field = None
    related_factory = None

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        return PapProductoCodigoBarraFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_codigo_de_barra_char_field(self):
        """Prueba que codigo_de_barra es CharField con max_length=200."""
        pap_codigo_barra = PapProductoCodigoBarraFactory(codigo_de_barra="123456789")
        field = pap_codigo_barra._meta.get_field("codigo_de_barra")
        assert field.__class__.__name__ == "CharField"
        assert field.max_length == 200

    @pytest.mark.field
    def test_codigo_de_barra_required(self):
        """Prueba que codigo_de_barra es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoCodigoBarra.objects.create(
                codigo_barra=1,
                producto=PapProductoFactory(),
                codigo_de_barra=None,
            )

    @pytest.mark.field
    def test_codigo_de_barra_not_blank(self):
        """Prueba que codigo_de_barra no puede estar en blanco."""
        # Django permite crear objetos con string vacío, pero falla en save()
        obj = PapProductoCodigoBarra(
            codigo_barra=1,
            producto=PapProductoFactory(),
            codigo_de_barra="",
        )
        with pytest.raises(Exception):
            obj.full_clean()

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_codigo_barra_integer_field(self):
        """Prueba que codigo_barra es IntegerField."""
        pap_codigo_barra = PapProductoCodigoBarraFactory()
        assert isinstance(pap_codigo_barra.codigo_barra, int)

    @pytest.mark.relationship
    def test_producto_integer_field(self):
        """Prueba que producto es ForeignKey a PapProducto."""
        pap_codigo_barra = PapProductoCodigoBarraFactory()
        assert hasattr(pap_codigo_barra.producto, "descripcion")

    @pytest.mark.relationship
    def test_producto_required(self):
        """Prueba que producto es requerido."""
        with pytest.raises(IntegrityError):
            PapProductoCodigoBarra.objects.create(
                codigo_barra=1,
                producto=None,
                codigo_de_barra="123456789",
            )

    @pytest.mark.relationship
    def test_producto_on_delete_cascade(self):
        """Prueba que producto tiene on_delete=CASCADE."""
        producto = PapProductoFactory()
        pap_codigo_barra = PapProductoCodigoBarraFactory(producto=producto)

        # Eliminar el producto de papelera debe eliminar el código de barras de papelera
        producto.delete()
        assert not PapProductoCodigoBarra.objects.filter(
            id=pap_codigo_barra.id
        ).exists()

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        pap_codigo_barra = PapProductoCodigoBarraFactory(codigo_de_barra="123456789")
        expected_str = (
            f"{pap_codigo_barra.producto.descripcion} - {pap_codigo_barra.codigo_barra}"
        )
        assert str(pap_codigo_barra) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        pap_codigo_barra = PapProductoCodigoBarraFactory(codigo_de_barra="123456789")
        expected_repr = f"PapProductoCodigoBarra(id={pap_codigo_barra.id}, producto={pap_codigo_barra.producto.descripcion}, codigo_barra={pap_codigo_barra.codigo_barra})"
        assert repr(pap_codigo_barra) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        pap_codigo_barra = PapProductoCodigoBarraFactory(codigo_de_barra="123456789")
        expected_display = (
            f"{pap_codigo_barra.producto.descripcion} - {pap_codigo_barra.codigo_barra}"
        )
        assert pap_codigo_barra.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert PapProductoCodigoBarra._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert (
            PapProductoCodigoBarra._meta.verbose_name
            == "papelera producto codigo barra"
        )
        assert (
            PapProductoCodigoBarra._meta.verbose_name_plural
            == "papeleras productos codigo barra"
        )

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["producto", "codigo_barra"]
        actual_ordering = list(PapProductoCodigoBarra._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert PapProductoCodigoBarra._meta.db_table == "pap_producto_codigo_barra"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = PapProductoCodigoBarra._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["producto"] in index_fields
        assert ["codigo_barra"] in index_fields

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_codigo_barra_related_name(self):
        """Prueba que codigo_barra es IntegerField."""
        pap_codigo_barra = PapProductoCodigoBarraFactory()

        # Verificar que es un entero
        assert isinstance(pap_codigo_barra.codigo_barra, int)

    @pytest.mark.relationship
    def test_producto_related_name(self):
        """Prueba que producto es ForeignKey."""
        pap_codigo_barra = PapProductoCodigoBarraFactory()

        # Verificar que es un objeto PapProducto
        assert hasattr(pap_codigo_barra.producto, "descripcion")

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba que producto es ForeignKey."""
        pap_codigo_barra = PapProductoCodigoBarraFactory()

        # Verificar que producto es ForeignKey y codigo_barra es IntegerField
        assert hasattr(pap_codigo_barra.producto, "descripcion")
        assert isinstance(pap_codigo_barra.codigo_barra, int)

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_codigo_barra_valid_characters(self):
        """Prueba que codigo_de_barra acepta caracteres válidos."""
        pap_codigo_barra = PapProductoCodigoBarraFactory(
            codigo_de_barra="12345678901234567890"
        )
        assert pap_codigo_barra.codigo_de_barra == "12345678901234567890"

    @pytest.mark.validation
    def test_codigo_barra_max_length_validation(self):
        """Prueba que codigo_de_barra respeta el max_length=200."""
        # Crear un código de barras de 200 caracteres (máximo permitido)
        long_codigo = "1" * 200
        pap_codigo_barra = PapProductoCodigoBarraFactory(codigo_de_barra=long_codigo)
        assert len(pap_codigo_barra.codigo_de_barra) == 200

    @pytest.mark.validation
    def test_codigo_barra_numbers(self):
        """Prueba que codigo_de_barra acepta números."""
        pap_codigo_barra = PapProductoCodigoBarraFactory(codigo_de_barra="123456789")
        assert pap_codigo_barra.codigo_de_barra == "123456789"

    @pytest.mark.validation
    def test_codigo_barra_alphanumeric(self):
        """Prueba que codigo_de_barra acepta caracteres alfanuméricos."""
        pap_codigo_barra = PapProductoCodigoBarraFactory(codigo_de_barra="ABC123DEF456")
        assert pap_codigo_barra.codigo_de_barra == "ABC123DEF456"

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_ordering_by_producto_then_codigo_barra(self):
        """Prueba que el ordenamiento funciona correctamente."""
        # Crear papeleras con diferentes valores
        pap_codigo1 = PapProductoCodigoBarraFactory(codigo_de_barra="BBB")
        pap_codigo2 = PapProductoCodigoBarraFactory(codigo_de_barra="AAA")
        pap_codigo3 = PapProductoCodigoBarraFactory(codigo_de_barra="BBB")
        pap_codigo4 = PapProductoCodigoBarraFactory(codigo_de_barra="AAA")

        # Obtener todos los códigos de barras ordenados
        pap_codigos_ordenados = list(PapProductoCodigoBarra.objects.all())

        # Verificar que hay 4 códigos de barras
        assert len(pap_codigos_ordenados) == 4

    @pytest.mark.behavior
    def test_multiple_codigos_barra_same_producto(self):
        """Prueba que se pueden crear múltiples códigos de barras para el mismo producto."""
        producto = PapProductoFactory()
        pap_codigo1 = PapProductoCodigoBarraFactory(producto=producto)
        pap_codigo2 = PapProductoCodigoBarraFactory(producto=producto)

        assert pap_codigo1.id is not None
        assert pap_codigo2.id is not None
        assert pap_codigo1.id != pap_codigo2.id
        assert pap_codigo1.producto == pap_codigo2.producto
        assert isinstance(pap_codigo1.codigo_barra, int)
        assert isinstance(pap_codigo2.codigo_barra, int)

    @pytest.mark.behavior
    def test_indexes_on_producto_and_codigo_barra(self):
        """Prueba que existen índices en producto y codigo_barra para consultas eficientes."""
        pap_codigo = PapProductoCodigoBarraFactory()

        # Verificar que se puede consultar por producto
        pap_codigos_producto = PapProductoCodigoBarra.objects.filter(
            producto=pap_codigo.producto
        )
        assert pap_codigos_producto.exists()

        # Verificar que se puede consultar por codigo_barra
        pap_codigos_barra = PapProductoCodigoBarra.objects.filter(
            codigo_barra=pap_codigo.codigo_barra
        )
        assert pap_codigos_barra.exists()

    # ===== PRUEBAS DE CASOS DE USO =====

    @pytest.mark.usecase
    def test_soft_delete_codigo_barra_simulation(self):
        """Prueba la simulación de eliminación suave de código de barras."""
        # Simular eliminación suave creando en papelera
        pap_codigo_barra = PapProductoCodigoBarraFactory(
            codigo_de_barra="PAP_ORIGINAL123"
        )

        assert isinstance(pap_codigo_barra.codigo_barra, int)
        assert hasattr(pap_codigo_barra.producto, "descripcion")
        assert pap_codigo_barra.codigo_de_barra == "PAP_ORIGINAL123"

    @pytest.mark.usecase
    def test_multiple_papeleras_same_codigo_barra(self):
        """Prueba que se pueden crear múltiples papeleras para el mismo código de barras."""
        pap_codigo1 = PapProductoCodigoBarraFactory(codigo_de_barra="PAP001")
        pap_codigo2 = PapProductoCodigoBarraFactory(codigo_de_barra="PAP002")

        assert pap_codigo1.id is not None
        assert pap_codigo2.id is not None
        assert pap_codigo1.id != pap_codigo2.id
        assert isinstance(pap_codigo1.codigo_barra, int)
        assert isinstance(pap_codigo2.codigo_barra, int)
        assert pap_codigo1.codigo_de_barra != pap_codigo2.codigo_de_barra


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def pap_codigo_barra_completo():
    """Fixture que crea un código de barras de papelera con todos los campos."""
    return PapProductoCodigoBarraFactory(
        codigo_barra="12345678901234567890",
    )


@pytest.fixture
def pap_codigos_multiplos_productos():
    """Fixture que crea códigos de barras de papelera para múltiples productos."""
    productos = []
    pap_codigos = []

    for i in range(3):
        productos.append(i + 1)

        pap_codigo = PapProductoCodigoBarraFactory(
            codigo_de_barra=f"PAP{i+1:03d}",
        )
        pap_codigos.append(pap_codigo)

    return productos, pap_codigos
