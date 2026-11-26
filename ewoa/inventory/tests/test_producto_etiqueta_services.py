"""
Tests para ProductoEtiquetaService
"""

import pytest
from django.contrib.auth.models import Permission
from django.test import TestCase
from rest_framework.test import APITestCase

from ewoa.inventory.errors.errores_producto_etiqueta import (
    ProductoEtiquetaAlreadyExistsError,
    ProductoEtiquetaCreateError,
    ProductoEtiquetaDeleteError,
    ProductoEtiquetaInUseError,
    ProductoEtiquetaNotFoundError,
    ProductoEtiquetaPermissionError,
    ProductoEtiquetaValidationError,
)
from ewoa.inventory.models.productos import ProductoEtiqueta
from ewoa.inventory.serializers.producto_etiqueta import ProductoEtiquetaSerializer
from ewoa.inventory.services.producto_etiqueta_services import ProductoEtiquetaService
from ewoa.users.models import User


class ProductoEtiquetaServiceTestCase(TestCase):
    """Tests para ProductoEtiquetaService"""

    def setUp(self):
        """Configurar datos de prueba"""
        self.user = User.objects.create_user(
            username="testuser", email="test@example.com", password="testpass123"
        )
        # Asignar todos los permisos necesarios para ProductoEtiqueta
        permissions = Permission.objects.filter(
            codename__in=[
                "add_productoetiqueta",
                "view_productoetiqueta",
                "change_productoetiqueta",
                "delete_productoetiqueta",
            ],
            content_type__app_label="inventory",
        )
        self.user.user_permissions.set(permissions)
        self.etiqueta_data = {"etiqueta": "Test Tag"}
        self.serializer = ProductoEtiquetaSerializer(data=self.etiqueta_data)

    def test_create_etiqueta_success(self):
        """Test crear etiqueta exitosamente"""
        self.serializer.is_valid()
        result = ProductoEtiquetaService.create_etiqueta(self.user, self.serializer)

        self.assertIn("message", result)
        self.assertIn("data", result)
        self.assertEqual(result["data"]["etiqueta"], "TEST TAG")
        self.assertTrue(ProductoEtiqueta.objects.filter(etiqueta="TEST TAG").exists())

    def test_create_etiqueta_duplicate(self):
        """Test crear etiqueta duplicada"""
        # Crear primera etiqueta
        ProductoEtiqueta.objects.create(etiqueta="TEST TAG")

        # Intentar crear duplicada - el servicio envuelve la excepción en ProductoEtiquetaCreateError
        with self.assertRaises(ProductoEtiquetaCreateError):
            ProductoEtiquetaService.create_etiqueta(self.user, self.serializer)

    def test_get_etiqueta_by_id_success(self):
        """Test obtener etiqueta por ID exitosamente"""
        etiqueta = ProductoEtiqueta.objects.create(etiqueta="TEST TAG")
        result = ProductoEtiquetaService.get_etiqueta_by_id(self.user, etiqueta.id)

        self.assertIn("message", result)
        self.assertIn("data", result)
        self.assertEqual(result["data"]["id"], etiqueta.id)
        self.assertEqual(result["data"]["etiqueta"], "TEST TAG")

    def test_get_etiqueta_by_id_not_found(self):
        """Test obtener etiqueta inexistente"""
        # El servicio envuelve la excepción en ProductoEtiquetaValidationError
        with self.assertRaises(ProductoEtiquetaValidationError):
            ProductoEtiquetaService.get_etiqueta_by_id(self.user, 999)

    def test_get_etiquetas_list_success(self):
        """Test obtener lista de etiquetas"""
        ProductoEtiqueta.objects.create(etiqueta="TAG 1")
        ProductoEtiqueta.objects.create(etiqueta="TAG 2")

        result = ProductoEtiquetaService.get_etiquetas_list(self.user)

        self.assertIn("message", result)
        self.assertIn("data", result)
        self.assertIn("count", result)
        self.assertEqual(result["count"], 2)

    def test_get_etiquetas_list_with_search(self):
        """Test obtener lista de etiquetas con búsqueda"""
        ProductoEtiqueta.objects.create(etiqueta="TAG 1")
        ProductoEtiqueta.objects.create(etiqueta="TAG 2")
        ProductoEtiqueta.objects.create(etiqueta="OTHER")

        result = ProductoEtiquetaService.get_etiquetas_list(self.user, "TAG")

        self.assertEqual(result["count"], 2)
        self.assertTrue(all("TAG" in item["etiqueta"] for item in result["data"]))

    def test_update_etiqueta_success(self):
        """Test actualizar etiqueta exitosamente"""
        etiqueta = ProductoEtiqueta.objects.create(etiqueta="OLD TAG")
        update_data = {"etiqueta": "NEW TAG"}
        # El serializer necesita la instancia para actualizar
        serializer = ProductoEtiquetaSerializer(instance=etiqueta, data=update_data)
        serializer.is_valid(raise_exception=True)

        result = ProductoEtiquetaService.update_etiqueta(
            self.user, etiqueta.id, serializer
        )

        self.assertIn("message", result)
        self.assertIn("data", result)
        self.assertEqual(result["data"]["etiqueta"], "NEW TAG")

        # Verificar que se actualizó en la base de datos
        etiqueta.refresh_from_db()
        self.assertEqual(etiqueta.etiqueta, "NEW TAG")

    def test_delete_etiqueta_success(self):
        """Test eliminar etiqueta exitosamente"""
        etiqueta = ProductoEtiqueta.objects.create(etiqueta="TO DELETE")

        result = ProductoEtiquetaService.delete_etiqueta(self.user, etiqueta.id)

        self.assertIn("message", result)
        self.assertIn("data", result)
        self.assertFalse(ProductoEtiqueta.objects.filter(id=etiqueta.id).exists())

    def test_delete_etiqueta_not_found(self):
        """Test eliminar etiqueta inexistente"""
        # El servicio envuelve la excepción en ProductoEtiquetaDeleteError
        with self.assertRaises(ProductoEtiquetaDeleteError):
            ProductoEtiquetaService.delete_etiqueta(self.user, 999)

    def test_get_or_create_etiqueta_new(self):
        """Test obtener o crear etiqueta nueva"""
        result = ProductoEtiquetaService.get_or_create_etiqueta("NEW TAG")

        self.assertIsInstance(result, ProductoEtiqueta)
        self.assertEqual(result.etiqueta, "NEW TAG")
        self.assertTrue(ProductoEtiqueta.objects.filter(etiqueta="NEW TAG").exists())

    def test_get_or_create_etiqueta_existing(self):
        """Test obtener etiqueta existente"""
        existing = ProductoEtiqueta.objects.create(etiqueta="EXISTING TAG")
        result = ProductoEtiquetaService.get_or_create_etiqueta("existing tag")

        self.assertEqual(result.id, existing.id)
        self.assertEqual(result.etiqueta, "EXISTING TAG")
