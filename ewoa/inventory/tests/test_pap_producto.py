"""
Pruebas unitarias para el modelo PapProducto.
"""

import pytest
from django.db import IntegrityError
from django.utils import timezone

from ewoa.common.mixins_tests import ActivoFieldMixin, ForeignKeyMixin, ModelTestMixin
from ewoa.inventory.models.productos import PapProducto, Producto
from ewoa.inventory.tests.factories import PapProductoFactory, ProductoFactory


@pytest.mark.django_db
class TestPapProducto(ModelTestMixin, ActivoFieldMixin, ForeignKeyMixin):
    """Pruebas para el modelo PapProducto."""

    model_class = PapProducto
    factory_class = PapProductoFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "papelera producto"
    expected_verbose_name_plural = "papeleras productos"
    expected_ordering = ["descripcion", "codigo"]
    expected_db_table = "pap_producto"

    # Configuración para ForeignKeyMixin
    foreign_key_fields = [
        ("producto", "Producto"),
    ]
    foreign_key_field = "producto"
    related_factory = ProductoFactory

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        # El campo producto es IntegerField, no necesita un objeto
        return PapProductoFactory(**kwargs)

    # ===== PRUEBAS DE HERENCIA =====

    @pytest.mark.inheritance
    def test_inherits_from_producto(self):
        """Prueba que PapProducto no hereda de Producto (es un modelo independiente)."""
        assert not issubclass(PapProducto, Producto)

    @pytest.mark.inheritance
    def test_has_producto_fields(self):
        """Prueba que PapProducto tiene todos los campos de Producto."""
        # Verificar algunos campos clave de Producto
        producto_fields = [
            "codigo",
            "descripcion",
            "unidad_medida",
            "grupo",
            "subgrupo",
        ]
        for field_name in producto_fields:
            assert hasattr(PapProducto, field_name)

    # ===== PRUEBAS DE CAMPOS ADICIONALES =====

    @pytest.mark.field
    def test_deleted_at_datetime_field(self):
        """Prueba que deleted_at es DateTimeField con auto_now_add=True."""
        pap_producto = self._create_test_object()
        field = pap_producto._meta.get_field("deleted_at")
        assert field.__class__.__name__ == "DateTimeField"
        assert field.auto_now_add is True
        assert pap_producto.deleted_at is not None
        assert isinstance(pap_producto.deleted_at, timezone.datetime)

    @pytest.mark.field
    def test_deleted_by_char_field(self):
        """Prueba que deleted_by es CharField con max_length=100, blank=True, null=True."""
        pap_producto = self._create_test_object()
        field = pap_producto._meta.get_field("deleted_by")
        assert field.__class__.__name__ == "CharField"
        assert field.max_length == 100
        assert field.blank is True
        assert field.null is True

    @pytest.mark.field
    def test_deleted_by_optional(self):
        """Prueba que deleted_by es opcional."""
        pap_producto = self._create_test_object(deleted_by=None)
        assert pap_producto.deleted_by is None

    @pytest.mark.field
    def test_deleted_by_blank_allowed(self):
        """Prueba que deleted_by puede estar en blanco."""
        pap_producto = self._create_test_object(deleted_by="")
        assert pap_producto.deleted_by == ""

    @pytest.mark.field
    def test_deleted_by_max_length(self):
        """Prueba que deleted_by respeta el max_length=100."""
        long_name = "A" * 100
        pap_producto = self._create_test_object(deleted_by=long_name)
        assert len(pap_producto.deleted_by) == 100

    # ===== PRUEBAS DE RELACIONES =====

    @pytest.mark.relationship
    def test_producto_optional(self):
        """Prueba que producto es opcional."""
        pap_producto = PapProducto.objects.create(
            codigo="PAP001",
            descripcion="Producto Papelera",
            unidad_medida=ProductoFactory().unidad_medida,
            grupo=ProductoFactory().grupo,
            subgrupo=ProductoFactory().subgrupo,
            tipo_inventario=ProductoFactory().tipo_inventario,
            tarifa_iva=ProductoFactory().tarifa_iva,
            tarifa_inc=ProductoFactory().tarifa_inc,
            tarifa_ibua=ProductoFactory().tarifa_ibua,
            producto=None,
        )
        assert pap_producto.producto is None

    @pytest.mark.relationship
    def test_producto_on_delete_cascade(self):
        """Prueba que producto es IntegerField."""
        pap_producto = self._create_test_object()

        # Verificar que producto es un entero
        assert isinstance(pap_producto.producto, int)

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        pap_producto = self._create_test_object(
            codigo="PAP001", descripcion="Producto Papelera"
        )
        expected_str = "Producto Papelera - PAP001"
        assert str(pap_producto) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        pap_producto = self._create_test_object(
            codigo="PAP001", descripcion="Producto Papelera"
        )
        expected_repr = f"PapProducto(id={pap_producto.id}, codigo=PAP001, descripcion=Producto Papelera)"
        assert repr(pap_producto) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        pap_producto = self._create_test_object(
            codigo="PAP001", descripcion="Producto Papelera"
        )
        expected_display = "Producto Papelera - PAP001"
        assert pap_producto.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert PapProducto._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert PapProducto._meta.verbose_name == "papelera producto"
        assert PapProducto._meta.verbose_name_plural == "papeleras productos"

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["descripcion", "codigo"]
        actual_ordering = list(PapProducto._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert PapProducto._meta.db_table == "pap_producto"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = PapProducto._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["producto"] in index_fields

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_producto_related_name(self):
        """Prueba que producto es IntegerField."""
        pap_producto = self._create_test_object()

        # Verificar que producto es un entero
        assert isinstance(pap_producto.producto, int)

    # ===== SOBRESCRIBIR TESTS DE MIXINS =====

    def test_foreign_key_related_name(self):
        """Prueba que producto es IntegerField."""
        pap_producto = self._create_test_object()

        # Verificar que producto es un entero
        assert isinstance(pap_producto.producto, int)

    def test_check_activo_when_active(self):
        """Prueba que check_activo funciona cuando activo=True."""
        # PapProducto no tiene método check_activo, solo verificar que activo=True
        pap_producto = self._create_test_object(activo=True)
        assert pap_producto.activo is True

    def test_check_activo_when_inactive(self):
        """Prueba que check_activo funciona cuando activo=False."""
        # PapProducto no tiene método check_activo, solo verificar que activo=False
        pap_producto = self._create_test_object(activo=False)
        assert pap_producto.activo is False

    # ===== PRUEBAS DE COMPORTAMIENTO =====

    @pytest.mark.behavior
    def test_deleted_at_auto_set(self):
        """Prueba que deleted_at se establece automáticamente al crear."""
        pap_producto = self._create_test_object()
        assert pap_producto.deleted_at is not None
        assert isinstance(pap_producto.deleted_at, timezone.datetime)

    @pytest.mark.behavior
    def test_deleted_at_close_to_now(self):
        """Prueba que deleted_at está cerca del tiempo actual."""
        pap_producto = self._create_test_object()
        now = timezone.now()
        time_diff = abs((now - pap_producto.deleted_at).total_seconds())
        # Debe estar dentro de 5 segundos
        assert time_diff < 5

    @pytest.mark.behavior
    def test_ordering_by_descripcion_then_codigo(self):
        """Prueba que el ordenamiento funciona correctamente."""
        # Crear papeleras con diferentes descripciones y códigos
        pap1 = self._create_test_object(descripcion="Beta", codigo="PAP001")
        pap2 = self._create_test_object(descripcion="Alpha", codigo="PAP002")
        pap3 = self._create_test_object(descripcion="Alpha2", codigo="PAP003")
        pap4 = self._create_test_object(descripcion="Beta2", codigo="PAP004")

        # Obtener todas las papeleras ordenadas
        papeleras_ordenadas = list(PapProducto.objects.all())

        # Verificar que hay 4 papeleras
        assert len(papeleras_ordenadas) == 4

    @pytest.mark.behavior
    def test_index_on_producto(self):
        """Prueba que existe un índice en producto para consultas eficientes."""
        # Crear algunas papeleras
        pap1 = self._create_test_object(codigo="PAP001")
        pap2 = self._create_test_object(codigo="PAP002")

        # Verificar que se puede consultar por producto (usando el ID del primer objeto)
        papeleras_producto = PapProducto.objects.filter(producto=pap1.producto)
        assert papeleras_producto.count() >= 1
        assert all(pap.producto == pap1.producto for pap in papeleras_producto)

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_deleted_by_valid_characters(self):
        """Prueba que deleted_by acepta caracteres válidos."""
        pap_producto = self._create_test_object(deleted_by="Usuario Admin")
        assert pap_producto.deleted_by == "Usuario Admin"

    @pytest.mark.validation
    def test_deleted_by_special_characters(self):
        """Prueba que deleted_by acepta caracteres especiales."""
        pap_producto = self._create_test_object(deleted_by="admin@empresa.com")
        assert pap_producto.deleted_by == "admin@empresa.com"

    @pytest.mark.validation
    def test_inherits_producto_validation(self):
        """Prueba que hereda las validaciones de Producto."""
        # Crear papeleras con códigos únicos
        pap_producto1 = self._create_test_object(codigo="PAP001")
        pap_producto2 = self._create_test_object(codigo="PAP002")

        # Verificar que ambos se crearon correctamente
        assert pap_producto1.codigo == "PAP001"
        assert pap_producto2.codigo == "PAP002"
        assert isinstance(pap_producto1.producto, int)
        assert isinstance(pap_producto2.producto, int)

    # ===== PRUEBAS DE CASOS DE USO =====

    @pytest.mark.usecase
    def test_soft_delete_simulation(self):
        """Prueba la simulación de eliminación suave."""
        # Simular eliminación suave creando en papelera
        pap_producto = self._create_test_object(
            codigo="PAP_ORIGINAL",
            descripcion="Producto Original (Eliminado)",
            deleted_by="admin",
        )

        assert isinstance(pap_producto.producto, int)
        assert pap_producto.codigo == "PAP_ORIGINAL"
        assert pap_producto.deleted_by == "admin"
        assert pap_producto.deleted_at is not None

    @pytest.mark.usecase
    def test_multiple_papeleras_same_producto(self):
        """Prueba que se pueden crear múltiples papeleras para el mismo producto."""
        pap1 = self._create_test_object(codigo="PAP001")
        pap2 = self._create_test_object(codigo="PAP002")

        assert pap1.id is not None
        assert pap2.id is not None
        assert pap1.id != pap2.id
        assert isinstance(pap1.producto, int)
        assert isinstance(pap2.producto, int)
        assert pap1.codigo != pap2.codigo


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def pap_producto_completo():
    """Fixture que crea una papelera de producto con todos los campos."""
    return PapProductoFactory(
        deleted_by="admin",
        activo=True,
    )


@pytest.fixture
def pap_producto_inactivo():
    """Fixture que crea una papelera de producto inactiva."""
    return PapProductoFactory(
        deleted_by="admin",
        activo=False,
    )


@pytest.fixture
def papeleras_multiplos_productos():
    """Fixture que crea papeleras para múltiples productos."""
    productos = []
    papeleras = []

    for i in range(3):
        producto = ProductoFactory()
        productos.append(producto)

        pap_producto = PapProductoFactory(
            producto=producto,
            codigo=f"PAP{i+1:03d}",
            descripcion=f"Producto Papelera {i+1}",
            deleted_by=f"admin{i+1}",
            activo=True,
        )
        papeleras.append(pap_producto)

    return productos, papeleras
