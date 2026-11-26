"""
Mixins reutilizables para pruebas unitarias de modelos.
Estos mixins NO se ejecutan como pruebas, solo se heredan.
"""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError


class ModelTestMixin:
    """Mixin base para pruebas de modelos Django."""

    # Estas propiedades deben ser definidas en cada clase de prueba
    model_class = None
    expected_verbose_name = ""
    expected_verbose_name_plural = ""
    expected_ordering = []

    def _create_test_object(self, **kwargs):
        """
        Método helper para crear objetos de prueba.
        Debe ser implementado en cada clase de prueba.
        """
        raise NotImplementedError(
            "Cada clase de prueba debe implementar _create_test_object()"
        )

    @pytest.mark.meta
    def test_verbose_name(self):
        """Prueba que el verbose_name está configurado correctamente."""
        assert self.model_class._meta.verbose_name == self.expected_verbose_name

    @pytest.mark.meta
    def test_verbose_name_plural(self):
        """Prueba que el verbose_name_plural está configurado correctamente."""
        assert (
            self.model_class._meta.verbose_name_plural
            == self.expected_verbose_name_plural
        )

    @pytest.mark.meta
    def test_ordering(self):
        """Prueba que el ordering está configurado correctamente."""
        actual_ordering = list(self.model_class._meta.ordering)
        assert actual_ordering == self.expected_ordering


class DescripcionFieldMixin:
    """Mixin para probar campos de descripción."""

    @pytest.mark.field
    def test_descripcion_required(self):
        """Prueba que descripcion es requerido."""
        with pytest.raises(ValidationError):
            obj = self.model_class()
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba representación string con descripcion."""
        obj = self._create_test_object(descripcion="Test Descripción")
        assert str(obj) == "Test Descripción"

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba propiedad display_name."""
        obj = self._create_test_object(descripcion="Test Descripción")
        assert obj.display_name == "Test Descripción"

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba. Debe ser sobrescrito por las clases hijas."""
        # Implementación por defecto - las clases hijas deben sobrescribir esto
        return self.model_class.objects.create(**kwargs)


class CodigoFieldMixin:
    """Mixin para probar campos de código."""

    @pytest.mark.field
    def test_codigo_required(self):
        """Prueba que codigo es requerido."""
        with pytest.raises(ValidationError):
            obj = self.model_class()
            obj.full_clean()

    @pytest.mark.field
    def test_codigo_unique(self):
        """Prueba que codigo es único."""
        self._create_test_object(codigo="TEST001")
        with pytest.raises(IntegrityError):
            self._create_test_object(codigo="TEST001")

    @pytest.mark.field
    def test_codigo_str_representation(self):
        """Prueba representación string con codigo."""
        obj = self._create_test_object(codigo="TEST001", descripcion="Test")
        assert str(obj) == "TEST001 - Test"


class TimestampsMixin:
    """Mixin para probar campos de timestamps."""

    @pytest.mark.field
    def test_created_at_auto_set(self):
        """Prueba que created_at se establece automáticamente."""
        obj = self._create_test_object()
        assert obj.created_at is not None

    @pytest.mark.field
    def test_updated_at_auto_set(self):
        """Prueba que updated_at se establece automáticamente."""
        obj = self._create_test_object()
        assert obj.updated_at is not None

    @pytest.mark.field
    def test_updated_at_changes_on_save(self):
        """Prueba que updated_at cambia al guardar."""
        obj = self._create_test_object()
        original_updated = obj.updated_at

        # Esperar un poco para asegurar diferencia de tiempo
        import time

        time.sleep(0.001)

        obj.descripcion = "Test Updated"
        obj.save()

        assert obj.updated_at > original_updated

    def _create_test_object(self):
        """Método helper para crear objetos de prueba. Debe ser sobrescrito por las clases hijas."""
        # Implementación por defecto - las clases hijas deben sobrescribir esto
        return self.model_class.objects.create(descripcion="Test")


class ForeignKeyMixin:
    """Mixin para probar relaciones ForeignKey."""

    @pytest.mark.relationship
    def test_foreign_key_required(self):
        """Prueba que la relación es requerida."""
        with pytest.raises(ValidationError):
            obj = self.model_class()
            obj.full_clean()

    @pytest.mark.relationship
    def test_foreign_key_related_name(self):
        """Prueba que el related_name funciona correctamente."""
        related_obj = self.related_factory()
        obj = self.model_class.objects.create(
            descripcion="Test", **{self.foreign_key_field: related_obj}
        )

        # Verificar que el related_name funciona
        related_objects = getattr(related_obj, self.related_name).all()
        assert obj in related_objects


class ActivoFieldMixin:
    """Mixin para probar el campo activo."""

    @pytest.mark.field
    def test_activo_default_true(self):
        """Prueba que el campo activo tiene default True."""
        obj = self._create_test_object()
        assert obj.activo is True

    @pytest.mark.field
    def test_activo_can_be_false(self):
        """Prueba que el campo activo puede ser False."""
        obj = self._create_test_object(activo=False)
        assert obj.activo is False

    @pytest.mark.field
    def test_activo_required(self):
        """Prueba que el campo activo es requerido."""
        # Crear objeto sin especificar activo debe usar default (True)
        obj = self._create_test_object()
        obj.full_clean()  # No debe lanzar excepción
        assert obj.activo is True

    @pytest.mark.method
    def test_check_activo_when_active(self):
        """Prueba que check_activo() no lanza excepción cuando está activo."""
        obj = self._create_test_object(activo=True)
        obj.check_activo()  # No debe lanzar excepción

    @pytest.mark.method
    def test_check_activo_when_inactive(self):
        """Prueba que check_activo() lanza excepción cuando está inactivo."""
        obj = self._create_test_object(activo=False)
        with pytest.raises(obj.ErrorInactivo):
            obj.check_activo()


class UniqueTogetherMixin:
    """Mixin para probar unique_together."""

    @pytest.mark.field
    def test_unique_together_constraint(self):
        """Prueba que unique_together funciona correctamente."""
        # Obtener los datos (puede ser un método o un diccionario)
        data = (
            self.unique_together_data()
            if callable(self.unique_together_data)
            else self.unique_together_data
        )

        # Crear primer objeto
        self.model_class.objects.create(**data)

        # Intentar crear segundo objeto con mismos valores
        with pytest.raises(IntegrityError):
            self.model_class.objects.create(**data)


class ModelMetaMixin:
    """Mixin para probar Meta del modelo."""

    @pytest.mark.model
    def test_verbose_name(self):
        """Prueba verbose_name."""
        assert self.model_class._meta.verbose_name == self.expected_verbose_name

    @pytest.mark.model
    def test_verbose_name_plural(self):
        """Prueba verbose_name_plural."""
        assert (
            self.model_class._meta.verbose_name_plural
            == self.expected_verbose_name_plural
        )

    @pytest.mark.model
    def test_ordering(self):
        """Prueba ordering."""
        assert self.model_class._meta.ordering == self.expected_ordering
