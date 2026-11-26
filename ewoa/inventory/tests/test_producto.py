"""
Pruebas unitarias para el modelo Producto.
"""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    CodigoFieldMixin,
    DescripcionFieldMixin,
    ForeignKeyMixin,
    ModelTestMixin,
    TimestampsMixin,
)
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.tests.factories import (
    DianIbuaTarifaFactory,
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    GrupoFactory,
    ProductoFactory,
    SubgrupoFactory,
    TipoDeInventarioFactory,
    UnidadDeMedidaFactory,
)


@pytest.mark.django_db
class TestProducto(
    ModelTestMixin,
    CodigoFieldMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    ActivoFieldMixin,
    ForeignKeyMixin,
):
    """Pruebas para el modelo Producto."""

    model_class = Producto
    factory_class = ProductoFactory

    # Configuración para ModelTestMixin
    expected_verbose_name = "producto"
    expected_verbose_name_plural = "productos"
    expected_ordering = ["descripcion", "codigo"]
    expected_db_table = "inp_producto"

    # Configuración para CodigoFieldMixin
    expected_codigo_max_length = 100
    expected_codigo_unique = True

    # Configuración para ForeignKeyMixin
    foreign_key_fields = [
        ("unidad_medida", "UnidadDeMedida"),
        ("grupo", "Grupo"),
        ("subgrupo", "Subgrupo"),
        ("tipo_inventario", "TipoDeInventario"),
        ("tarifa_iva", "DianTarifaIva"),
        ("tarifa_inc", "DianTarifaInc"),
        ("tarifa_ibua", "DianIbuaTarifa"),
    ]
    foreign_key_field = "unidad_medida"  # Campo para el test del mixin
    related_factory = UnidadDeMedidaFactory

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba con todos los campos requeridos."""
        if "unidad_medida" not in kwargs:
            kwargs["unidad_medida"] = UnidadDeMedidaFactory()
        if "grupo" not in kwargs:
            kwargs["grupo"] = GrupoFactory()
        if "subgrupo" not in kwargs:
            kwargs["subgrupo"] = SubgrupoFactory()
        if "tipo_inventario" not in kwargs:
            kwargs["tipo_inventario"] = TipoDeInventarioFactory()
        if "tarifa_iva" not in kwargs:
            kwargs["tarifa_iva"] = DianTarifaIvaFactory()
        if "tarifa_inc" not in kwargs:
            kwargs["tarifa_inc"] = DianTarifaIncFactory()
        if "tarifa_ibua" not in kwargs:
            kwargs["tarifa_ibua"] = DianIbuaTarifaFactory()
        return ProductoFactory(**kwargs)

    # ===== PRUEBAS DE CAMPOS =====

    @pytest.mark.field
    def test_codigo_slug_field(self):
        """Prueba que codigo es un SlugField."""
        producto = self._create_test_object()
        field = producto._meta.get_field("codigo")
        assert field.__class__.__name__ == "SlugField"

    @pytest.mark.field
    def test_codigo_max_length(self):
        """Prueba que codigo tiene max_length=100."""
        producto = self._create_test_object()
        field = producto._meta.get_field("codigo")
        assert field.max_length == 100

    @pytest.mark.field
    def test_codigo_unique(self):
        """Prueba que codigo es único."""
        import time

        codigo_unico = f"PROD{int(time.time() * 1000)}"
        producto = self._create_test_object(codigo=codigo_unico)

        # Intentar crear otro producto con el mismo código debe fallar
        with pytest.raises((IntegrityError, ValidationError)):
            self._create_test_object(codigo=codigo_unico)

    @pytest.mark.field
    def test_referencia_optional(self):
        """Prueba que referencia es opcional."""
        producto = self._create_test_object(referencia=None)
        assert producto.referencia is None

    @pytest.mark.field
    def test_referencia_max_length(self):
        """Prueba que referencia tiene max_length=250."""
        producto = self._create_test_object()
        field = producto._meta.get_field("referencia")
        assert field.max_length == 250

    @pytest.mark.field
    def test_maneja_existencias_default_true(self):
        """Prueba que maneja_existencias tiene default=True."""
        producto = self._create_test_object()
        assert producto.maneja_existencias is True

    @pytest.mark.field
    def test_usar_en_facturacion_default_true(self):
        """Prueba que usar_en_facturacion tiene default=True."""
        producto = self._create_test_object()
        assert producto.usar_en_facturacion is True

    @pytest.mark.field
    def test_fecha_creacion_optional(self):
        """Prueba que fecha_creacion es opcional."""
        producto = self._create_test_object(fecha_creacion=None)
        assert producto.fecha_creacion is None

    @pytest.mark.field
    def test_costo_ultimo_default_zero(self):
        """Prueba que costo_ultimo tiene default=0."""
        producto = self._create_test_object()
        assert producto.costo_ultimo == 0

    @pytest.mark.field
    def test_costo_ultimo_decimal_places(self):
        """Prueba que costo_ultimo tiene 4 decimales."""
        producto = self._create_test_object()
        field = producto._meta.get_field("costo_ultimo")
        assert field.decimal_places == 4
        assert field.max_digits == 12

    @pytest.mark.field
    def test_contenido_mililitros_default_zero(self):
        """Prueba que contenido_mililitros tiene default=0."""
        producto = self._create_test_object()
        assert producto.contenido_mililitros == 0

    @pytest.mark.field
    def test_contenido_mililitros_decimal_places(self):
        """Prueba que contenido_mililitros tiene 2 decimales."""
        producto = self._create_test_object()
        field = producto._meta.get_field("contenido_mililitros")
        assert field.decimal_places == 2
        assert field.max_digits == 6

    @pytest.mark.field
    def test_icui_aplica_default_false(self):
        """Prueba que icui_aplica tiene default=False."""
        producto = self._create_test_object()
        assert producto.icui_aplica is False

    @pytest.mark.field
    def test_aiu_componente_optional(self):
        """Prueba que aiu_componente es opcional."""
        producto = self._create_test_object(aiu_componente=None)
        assert producto.aiu_componente is None

    @pytest.mark.field
    def test_aiu_suma_default_false(self):
        """Prueba que aiu_suma tiene default=False."""
        producto = self._create_test_object()
        assert producto.aiu_suma is False

    @pytest.mark.field
    def test_foto_optional(self):
        """Prueba que foto es opcional."""
        producto = self._create_test_object(foto=None)
        assert producto.foto is None

    @pytest.mark.field
    def test_foto_field_type(self):
        """Prueba que foto es Base64Field."""
        producto = self._create_test_object()
        field = producto._meta.get_field("foto")
        assert field.__class__.__name__ == "Base64Field"

    # ===== PRUEBAS DE RELACIONES =====
    # Nota: Los campos unidad_medida, grupo, subgrupo, tipo_inventario, tarifa_iva,
    # tarifa_inc y tarifa_ibua son opcionales (null=True, blank=True) en el modelo,
    # por lo que no se requieren tests de validación de campos requeridos.

    @pytest.mark.relationship
    def test_unidad_medida_on_delete_restrict(self):
        """Prueba que unidad_medida tiene on_delete=RESTRICT."""
        unidad_medida = UnidadDeMedidaFactory()
        producto = self._create_test_object(unidad_medida=unidad_medida)

        # Eliminar la unidad_medida debe fallar por RESTRICT
        with pytest.raises(Exception):  # Puede ser RestrictedError o IntegrityError
            unidad_medida.delete()

    @pytest.mark.relationship
    def test_grupo_on_delete_restrict(self):
        """Prueba que grupo tiene on_delete=RESTRICT."""
        grupo = GrupoFactory()
        producto = self._create_test_object(grupo=grupo)

        # Eliminar el grupo debe fallar por RESTRICT
        with pytest.raises(Exception):  # Puede ser RestrictedError o IntegrityError
            grupo.delete()

    @pytest.mark.relationship
    def test_subgrupo_on_delete_restrict(self):
        """Prueba que subgrupo tiene on_delete=RESTRICT."""
        subgrupo = SubgrupoFactory()
        producto = self._create_test_object(subgrupo=subgrupo)

        # Eliminar el subgrupo debe fallar por RESTRICT
        with pytest.raises(Exception):  # Puede ser RestrictedError o IntegrityError
            subgrupo.delete()

    @pytest.mark.relationship
    def test_tipo_inventario_on_delete_restrict(self):
        """Prueba que tipo_inventario tiene on_delete=RESTRICT."""
        tipo_inventario = TipoDeInventarioFactory()
        producto = self._create_test_object(tipo_inventario=tipo_inventario)

        # Eliminar el tipo_inventario debe fallar por RESTRICT
        with pytest.raises(Exception):  # Puede ser RestrictedError o IntegrityError
            tipo_inventario.delete()

    @pytest.mark.relationship
    def test_tarifa_iva_on_delete_restrict(self):
        """Prueba que tarifa_iva tiene on_delete=RESTRICT."""
        tarifa_iva = DianTarifaIvaFactory()
        producto = self._create_test_object(tarifa_iva=tarifa_iva)

        # Eliminar la tarifa_iva debe fallar por RESTRICT
        with pytest.raises(Exception):  # Puede ser RestrictedError o IntegrityError
            tarifa_iva.delete()

    @pytest.mark.relationship
    def test_tarifa_inc_on_delete_restrict(self):
        """Prueba que tarifa_inc tiene on_delete=RESTRICT."""
        tarifa_inc = DianTarifaIncFactory()
        producto = self._create_test_object(tarifa_inc=tarifa_inc)

        # Eliminar la tarifa_inc debe fallar por RESTRICT
        with pytest.raises(Exception):  # Puede ser RestrictedError o IntegrityError
            tarifa_inc.delete()

    @pytest.mark.relationship
    def test_tarifa_ibua_on_delete_restrict(self):
        """Prueba que tarifa_ibua tiene on_delete=RESTRICT."""
        tarifa_ibua = DianIbuaTarifaFactory()
        producto = self._create_test_object(tarifa_ibua=tarifa_ibua)

        # Eliminar la tarifa_ibua debe fallar por RESTRICT
        with pytest.raises(Exception):  # Puede ser RestrictedError o IntegrityError
            tarifa_ibua.delete()

    # ===== PRUEBAS DE MÉTODOS =====

    @pytest.mark.relationship
    def test_foreign_key_related_name(self):
        """Prueba el related_name de foreign keys."""
        # Sobrescribir el test del mixin porque Producto requiere muchos campos obligatorios
        unidad_medida = UnidadDeMedidaFactory()
        producto = self._create_test_object(unidad_medida=unidad_medida)

        # Verificar que el related_name funciona
        assert producto in unidad_medida.producto_unidad_medida.all()

    @pytest.mark.method
    def test_descripcion_str_representation(self):
        """Prueba la representación string del modelo con descripción."""
        producto = self._create_test_object(
            codigo="PROD001", descripcion="Producto Test"
        )
        expected_str = f"Producto Test - PROD001 - {producto.referencia}"
        assert str(producto) == expected_str

    @pytest.mark.method
    def test_descripcion_display_name(self):
        """Prueba la propiedad display_name con descripción."""
        producto = self._create_test_object(
            codigo="PROD001", descripcion="Producto Test"
        )
        expected_display = f"Producto Test - PROD001 - {producto.referencia}"
        assert producto.display_name == expected_display

    @pytest.mark.method
    def test_display_name_sin_referencia_no_muestra_none(self):
        """Sin referencia no debe aparecer el texto 'None' en display_name."""
        producto = self._create_test_object(
            codigo="38", descripcion="Gaseosa", referencia=None
        )
        assert producto.display_name == "Gaseosa - 38"
        assert str(producto) == "Gaseosa - 38"

    @pytest.mark.method
    def test_codigo_str_representation(self):
        """Prueba la representación string del modelo con código."""
        producto = self._create_test_object(codigo="TEST001", descripcion="Test")
        expected_str = f"Test - TEST001 - {producto.referencia}"
        assert str(producto) == expected_str

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        producto = self._create_test_object(
            codigo="PROD001", descripcion="Producto Test"
        )
        expected_str = f"Producto Test - PROD001 - {producto.referencia}"
        assert str(producto) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        producto = self._create_test_object(
            codigo="PROD001", descripcion="Producto Test"
        )
        expected_repr = (
            f"Producto(id={producto.id}, descripcion=Producto Test - PROD001)"
        )
        assert repr(producto) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        producto = self._create_test_object(
            codigo="PROD001", descripcion="Producto Test"
        )
        expected_display = f"Producto Test - PROD001 - {producto.referencia}"
        assert producto.display_name == expected_display

    # ===== PRUEBAS DE META =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que app_label es 'inventory'."""
        assert Producto._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba los verbose_name y verbose_name_plural."""
        assert Producto._meta.verbose_name == "producto"
        assert Producto._meta.verbose_name_plural == "productos"

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba el ordering del modelo."""
        expected_ordering = ["descripcion", "codigo"]
        actual_ordering = list(Producto._meta.ordering)
        assert actual_ordering == expected_ordering

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba el db_table del modelo."""
        assert Producto._meta.db_table == "inp_producto"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba los índices del modelo."""
        indexes = Producto._meta.indexes
        index_fields = [index.fields for index in indexes]
        assert ["descripcion"] in index_fields
        assert ["codigo"] in index_fields

    # ===== PRUEBAS DE VALIDACIÓN =====

    @pytest.mark.validation
    def test_codigo_slug_validation(self):
        """Prueba que codigo acepta solo caracteres válidos para slug."""
        # Código válido
        producto = self._create_test_object(codigo="prod-001")
        assert producto.codigo == "prod-001"

    @pytest.mark.validation
    def test_costo_ultimo_positive_validation(self):
        """Prueba que costo_ultimo acepta valores positivos."""
        producto = self._create_test_object(costo_ultimo=100.50)
        assert producto.costo_ultimo == 100.50

    @pytest.mark.validation
    def test_contenido_mililitros_positive_validation(self):
        """Prueba que contenido_mililitros acepta valores positivos."""
        producto = self._create_test_object(contenido_mililitros=500.75)
        assert producto.contenido_mililitros == 500.75

    # ===== PRUEBAS DE UNICIDAD =====

    @pytest.mark.uniqueness
    def test_codigo_unique_constraint(self):
        """Prueba que codigo tiene restricción de unicidad."""
        import time

        codigo_unico = f"PROD{int(time.time() * 1000)}"
        producto1 = self._create_test_object(codigo=codigo_unico)

        # Intentar crear otro producto con el mismo código debe fallar
        with pytest.raises((IntegrityError, ValidationError)):
            self._create_test_object(codigo=codigo_unico)

    # ===== PRUEBAS DE RELACIONES INVERSAS =====

    @pytest.mark.relationship
    def test_unidad_medida_related_name(self):
        """Prueba el related_name de unidad_medida."""
        unidad_medida = UnidadDeMedidaFactory()
        producto = self._create_test_object(unidad_medida=unidad_medida)

        # Verificar que el related_name funciona
        assert producto in unidad_medida.producto_unidad_medida.all()

    @pytest.mark.relationship
    def test_grupo_related_name(self):
        """Prueba el related_name de grupo."""
        grupo = GrupoFactory()
        producto = self._create_test_object(grupo=grupo)

        # Verificar que el related_name funciona
        assert producto in grupo.producto_grupo.all()

    @pytest.mark.relationship
    def test_subgrupo_related_name(self):
        """Prueba el related_name de subgrupo."""
        subgrupo = SubgrupoFactory()
        producto = self._create_test_object(subgrupo=subgrupo)

        # Verificar que el related_name funciona
        assert producto in subgrupo.producto_subgrupo.all()

    @pytest.mark.relationship
    def test_tipo_inventario_related_name(self):
        """Prueba el related_name de tipo_inventario."""
        tipo_inventario = TipoDeInventarioFactory()
        producto = self._create_test_object(tipo_inventario=tipo_inventario)

        # Verificar que el related_name funciona
        assert producto in tipo_inventario.producto_tipo_inventario.all()

    @pytest.mark.relationship
    def test_tarifa_iva_related_name(self):
        """Prueba el related_name de tarifa_iva."""
        tarifa_iva = DianTarifaIvaFactory()
        producto = self._create_test_object(tarifa_iva=tarifa_iva)

        # Verificar que el related_name funciona
        assert producto in tarifa_iva.producto_tarifa_iva.all()

    @pytest.mark.relationship
    def test_tarifa_inc_related_name(self):
        """Prueba el related_name de tarifa_inc."""
        tarifa_inc = DianTarifaIncFactory()
        producto = self._create_test_object(tarifa_inc=tarifa_inc)

        # Verificar que el related_name funciona
        assert producto in tarifa_inc.producto_tarifa_inc.all()

    @pytest.mark.relationship
    def test_tarifa_ibua_related_name(self):
        """Prueba el related_name de tarifa_ibua."""
        tarifa_ibua = DianIbuaTarifaFactory()
        producto = self._create_test_object(tarifa_ibua=tarifa_ibua)

        # Verificar que el related_name funciona
        assert producto in tarifa_ibua.producto_tarifa_ibua.all()


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def producto_completo():
    """Fixture que crea un producto con todos los campos."""
    return ProductoFactory(
        codigo="PROD001",
        descripcion="Producto de Prueba",
        referencia="REF001",
        maneja_existencias=True,
        usar_en_facturacion=True,
        costo_ultimo=100.50,
        contenido_mililitros=500.75,
        icui_aplica=True,
        aiu_suma=True,
    )


@pytest.fixture
def producto_minimo():
    """Fixture que crea un producto con solo los campos requeridos."""
    return ProductoFactory(
        codigo="PROD002",
        descripcion="Producto Mínimo",
    )


@pytest.mark.django_db
def test_precio_venta_export_usa_precio_lista_uno():
    from ewoa.inventory.tests.factories import ProductoPrecioFactory

    producto = ProductoFactory()
    ProductoPrecioFactory(producto=producto, numero_precio=2, precio=Decimal("99"))
    ProductoPrecioFactory(producto=producto, numero_precio=1, precio=Decimal("150"))

    assert producto.precio_venta_export == Decimal("150")


@pytest.mark.django_db
def test_obtener_columnas_imprimir_producto():
    from ewoa.inventory.models.productos import Producto

    columnas = Producto.obtener_columnas_imprimir()
    titulos = [col.titulo for col in columnas]

    assert titulos == [
        "Código",
        "Nombre",
        "Grupo",
        "Subgrupo",
        "Unidad de Medida",
        "Precio de Venta",
        "Costo",
        "Iva",
        "Maneja Existencias",
    ]
    assert [col.llave for col in columnas if col.llave.endswith("porcentaje")] == [
        "tarifa_iva.porcentaje"
    ]
