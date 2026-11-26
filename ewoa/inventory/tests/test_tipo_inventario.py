"""
Pruebas unitarias para el modelo TipoDeInventario.
"""

import pytest
from django.core.exceptions import ValidationError

from ewoa.common.mixins_tests import (
    ActivoFieldMixin,
    DescripcionFieldMixin,
    ModelMetaMixin,
    TimestampsMixin,
)
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.model
class TestTipoDeInventario(
    DescripcionFieldMixin, TimestampsMixin, ModelMetaMixin, ActivoFieldMixin
):
    """Pruebas para el modelo TipoDeInventario."""

    model_class = TipoDeInventario
    expected_verbose_name = "tipo de inventario"
    expected_verbose_name_plural = "tipos de inventario"
    expected_ordering = ["descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return TipoDeInventarioFactory(**kwargs)

    @pytest.fixture
    def tipo_inventario(self):
        """Fixture para crear un tipo de inventario de prueba."""
        return TipoDeInventarioFactory()

    @pytest.mark.method
    def test_str_representation(self, tipo_inventario):
        """Prueba la representación string del modelo."""
        assert str(tipo_inventario) == tipo_inventario.descripcion

    @pytest.mark.property
    def test_display_name_property(self, tipo_inventario):
        """Prueba la propiedad display_name."""
        assert tipo_inventario.display_name == str(tipo_inventario)
        assert tipo_inventario.display_name == tipo_inventario.descripcion

    @pytest.mark.model
    def test_meta_app_label(self):
        """Prueba que app_label está configurado correctamente."""
        assert TipoDeInventario._meta.app_label == "inventory"

    @pytest.mark.model
    def test_meta_ordering(self):
        """Prueba que ordering está configurado correctamente."""
        assert TipoDeInventario._meta.ordering == ["descripcion"]

    @pytest.mark.model
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert TipoDeInventario._meta.verbose_name == "tipo de inventario"
        assert TipoDeInventario._meta.verbose_name_plural == "tipos de inventario"

    @pytest.mark.field
    def test_tipo_inventario_default_no_definido(self, tipo_inventario):
        """El campo tipo_inventario inicia en No definido (0)."""
        assert (
            tipo_inventario.tipo_inventario
            == TipoInventarioClasificacionChoices.NO_DEFINIDO
        )

    @pytest.mark.field
    def test_tipo_inventario_acepta_clasificacion_servicio(self):
        """Prueba que tipo_inventario acepta valores de la enumeración."""
        obj = TipoDeInventarioFactory(
            tipo_inventario=TipoInventarioClasificacionChoices.SERVICIO
        )
        assert obj.tipo_inventario == 2
        assert obj.get_tipo_inventario_display() == "Servicio"

    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion es único."""
        TipoDeInventarioFactory(descripcion="Test Tipo")
        with pytest.raises(ValidationError):
            obj = TipoDeInventario(descripcion="Test Tipo")
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_blank_false(self):
        """Prueba que descripcion no puede estar en blanco."""
        with pytest.raises(ValidationError):
            obj = TipoDeInventario(descripcion="")
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_null_false(self):
        """Prueba que descripcion no puede ser null."""
        with pytest.raises(ValidationError):
            obj = TipoDeInventario(descripcion=None)
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_max_length(self):
        """Prueba la longitud máxima de descripcion."""
        max_length = TipoDeInventario._meta.get_field("descripcion").max_length
        long_descripcion = "x" * (max_length + 1)

        with pytest.raises(ValidationError):
            obj = TipoDeInventario(descripcion=long_descripcion)
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_max_length_valid(self):
        """Prueba que descripcion con longitud máxima es válida."""
        max_length = TipoDeInventario._meta.get_field("descripcion").max_length
        valid_descripcion = "x" * max_length

        obj = TipoDeInventario(descripcion=valid_descripcion)
        obj.full_clean()  # No debe lanzar excepción
        obj.save()

        assert obj.descripcion == valid_descripcion

    @pytest.mark.field
    def test_concepto_compra_default(self, tipo_inventario):
        """Prueba valor por defecto de concepto_compra."""
        assert tipo_inventario.concepto_compra == ConceptoCompraChoices.NINGUNO
        assert tipo_inventario.concepto_compra_desc == "Ninguno"

    @pytest.mark.field
    @pytest.mark.parametrize(
        "valor,etiqueta",
        [
            (ConceptoCompraChoices.COMPRAS, "Compras"),
            (ConceptoCompraChoices.SERVICIOS, "Servicios"),
            (ConceptoCompraChoices.HONORARIOS, "Honorarios"),
            (ConceptoCompraChoices.ARRENDAMIENTOS, "Arrendamientos"),
        ],
    )
    def test_concepto_compra_valores_validos(self, valor, etiqueta):
        """Prueba valores permitidos de concepto_compra."""
        obj = TipoDeInventarioFactory(concepto_compra=valor)
        assert obj.concepto_compra == valor
        assert obj.concepto_compra_desc == etiqueta

    @pytest.mark.field
    def test_concepto_compra_valor_invalido(self):
        """Prueba que concepto_compra rechaza valores fuera de rango."""
        with pytest.raises(ValidationError):
            obj = TipoDeInventario(
                descripcion="Tipo concepto inválido",
                concepto_compra=99,
            )
            obj.full_clean()
