"""
Tests para ProductoEtiqueta serializers
"""

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from ewoa.inventory.models.productos import ProductoEtiqueta
from ewoa.inventory.serializers.producto_etiqueta import (
    ProductoEtiquetaDisplaySerializer,
    ProductoEtiquetaListSerializer,
    ProductoEtiquetaReadSerializer,
    ProductoEtiquetaSearchSerializer,
    ProductoEtiquetaSerializer,
)


class ProductoEtiquetaSerializerTestCase(TestCase):
    """Tests para ProductoEtiquetaSerializer"""

    def test_serializer_valid_data(self):
        """Test serializer con datos válidos"""
        data = {"etiqueta": "Test Tag"}
        serializer = ProductoEtiquetaSerializer(data=data)

        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data["etiqueta"], "TEST TAG")

    def test_serializer_empty_etiqueta(self):
        """Test serializer con etiqueta vacía"""
        data = {"etiqueta": ""}
        serializer = ProductoEtiquetaSerializer(data=data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("etiqueta", serializer.errors)

    def test_serializer_etiqueta_too_long(self):
        """Test serializer con etiqueta muy larga"""
        data = {"etiqueta": "A" * 51}  # 51 caracteres
        serializer = ProductoEtiquetaSerializer(data=data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("etiqueta", serializer.errors)

    def test_serializer_etiqueta_normalization(self):
        """Test normalización de etiqueta"""
        data = {"etiqueta": "  test tag  "}
        serializer = ProductoEtiquetaSerializer(data=data)

        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data["etiqueta"], "TEST TAG")

    def test_serializer_create(self):
        """Test crear etiqueta con serializer"""
        data = {"etiqueta": "Test Tag"}
        serializer = ProductoEtiquetaSerializer(data=data)

        self.assertTrue(serializer.is_valid())
        etiqueta = serializer.save()

        self.assertIsInstance(etiqueta, ProductoEtiqueta)
        self.assertEqual(etiqueta.etiqueta, "TEST TAG")

    def test_serializer_update(self):
        """Test actualizar etiqueta con serializer"""
        etiqueta = ProductoEtiqueta.objects.create(etiqueta="OLD TAG")
        data = {"etiqueta": "New Tag"}
        serializer = ProductoEtiquetaSerializer(etiqueta, data=data)

        self.assertTrue(serializer.is_valid())
        updated_etiqueta = serializer.save()

        self.assertEqual(updated_etiqueta.etiqueta, "NEW TAG")
        self.assertEqual(updated_etiqueta.id, etiqueta.id)


class ProductoEtiquetaReadSerializerTestCase(TestCase):
    """Tests para ProductoEtiquetaReadSerializer"""

    def test_read_serializer_fields(self):
        """Test campos del serializer de lectura"""
        etiqueta = ProductoEtiqueta.objects.create(etiqueta="TEST TAG")
        serializer = ProductoEtiquetaReadSerializer(etiqueta)

        self.assertIn("id", serializer.data)
        self.assertIn("etiqueta", serializer.data)
        self.assertEqual(serializer.data["etiqueta"], "TEST TAG")


class ProductoEtiquetaListSerializerTestCase(TestCase):
    """Tests para ProductoEtiquetaListSerializer"""

    def test_list_serializer_fields(self):
        """Test campos del serializer de lista"""
        etiqueta = ProductoEtiqueta.objects.create(etiqueta="TEST TAG")
        serializer = ProductoEtiquetaListSerializer(etiqueta)

        self.assertIn("id", serializer.data)
        self.assertIn("etiqueta", serializer.data)
        self.assertEqual(serializer.data["etiqueta"], "TEST TAG")


class ProductoEtiquetaDisplaySerializerTestCase(TestCase):
    """Tests para ProductoEtiquetaDisplaySerializer"""

    def test_display_serializer_fields(self):
        """Test campos del serializer de display"""
        etiqueta = ProductoEtiqueta.objects.create(etiqueta="TEST TAG")
        serializer = ProductoEtiquetaDisplaySerializer(etiqueta)

        self.assertIn("value", serializer.data)
        self.assertIn("display_name", serializer.data)
        self.assertEqual(serializer.data["value"], etiqueta.id)
        self.assertEqual(serializer.data["display_name"], "TEST TAG")


class ProductoEtiquetaSearchSerializerTestCase(TestCase):
    """Tests para ProductoEtiquetaSearchSerializer"""

    def test_search_serializer_valid_data(self):
        """Test serializer de búsqueda con datos válidos"""
        data = {"search": "test search"}
        serializer = ProductoEtiquetaSearchSerializer(data=data)

        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data["search"], "test search")

    def test_search_serializer_empty_search(self):
        """Test serializer de búsqueda con búsqueda vacía"""
        data = {"search": ""}
        serializer = ProductoEtiquetaSearchSerializer(data=data)

        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data["search"], "")

    def test_search_serializer_no_search_param(self):
        """Test serializer de búsqueda sin parámetro search"""
        data = {}
        serializer = ProductoEtiquetaSearchSerializer(data=data)

        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data.get("search", ""), "")

    def test_search_serializer_search_too_long(self):
        """Test serializer de búsqueda con término muy largo"""
        data = {"search": "A" * 51}  # 51 caracteres
        serializer = ProductoEtiquetaSearchSerializer(data=data)

        self.assertFalse(serializer.is_valid())
        self.assertIn("search", serializer.errors)

    def test_search_serializer_normalization(self):
        """Test normalización del término de búsqueda"""
        data = {"search": "  test search  "}
        serializer = ProductoEtiquetaSearchSerializer(data=data)

        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data["search"], "test search")
