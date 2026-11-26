"""
Tests para ProductoEtiquetaViewSet
"""

import os
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from rest_framework import status
from rest_framework.test import APITestCase

from ewoa.inventory.models.productos import ProductoEtiqueta
from ewoa.users.models import User


def _run_multiten_admin_default_tests() -> bool:
    """API que toca admin_db / resolución multitenant sobre ``default``."""
    return os.environ.get("RUN_MULTITEN_ADMIN_DEFAULT_TESTS", "").lower() in (
        "1",
        "true",
        "yes",
    )


@pytest.mark.multiten_admin_default
@pytest.mark.skipif(
    not _run_multiten_admin_default_tests(),
    reason=(
        "Omitido por defecto: multitenant (admin_db). Con stack levantado y "
        "RUN_MULTITEN_ADMIN_DEFAULT_TESTS=1 ejecutar este módulo."
    ),
)
class ProductoEtiquetaViewSetTestCase(APITestCase):
    """Tests para ProductoEtiquetaViewSet"""

    def setUp(self):
        """Configurar datos de prueba"""
        self._patches = [
            patch(
                "ewoa.core.services.admin_db_service.AdminDbService._ensure_admin_connection",
                return_value=None,
            )
        ]
        for p in self._patches:
            p.start()

        self.user = User.objects.create_user(
            username="testuser", email="test@example.com", password="testpass123"
        )
        # Asignar permisos necesarios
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
        # Autenticar el usuario para las peticiones
        self.client.force_authenticate(user=self.user)

        self.etiqueta = ProductoEtiqueta.objects.create(etiqueta="TEST TAG")

        # Usar el path completo de la API
        self.url = "/api/inventario/producto-etiquetas/"

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        super().tearDown()

    def test_list_etiquetas_success(self):
        """Test listar etiquetas exitosamente"""
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertIn("count", response.data)

    def test_list_etiquetas_with_search(self):
        """Test listar etiquetas con búsqueda"""
        ProductoEtiqueta.objects.create(etiqueta="OTHER TAG")

        response = self.client.get(self.url, {"search": "TEST"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["data"][0]["etiqueta"], "TEST TAG")

    def test_retrieve_etiqueta_success(self):
        """Test obtener etiqueta por ID exitosamente"""
        url = f"{self.url}{self.etiqueta.id}/"
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertEqual(response.data["data"]["etiqueta"], "TEST TAG")

    def test_retrieve_etiqueta_not_found(self):
        """Test obtener etiqueta inexistente"""
        url = f"{self.url}999/"
        response = self.client.get(url)

        # El servicio devuelve 400 Bad Request cuando hay un error de validación
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_etiqueta_success(self):
        """Test crear etiqueta exitosamente"""
        data = {"etiqueta": "NEW TAG"}
        response = self.client.post(self.url, data, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("data", response.data)
        self.assertEqual(response.data["data"]["etiqueta"], "NEW TAG")
        self.assertTrue(ProductoEtiqueta.objects.filter(etiqueta="NEW TAG").exists())

    def test_create_etiqueta_duplicate(self):
        """Test crear etiqueta duplicada"""
        data = {"etiqueta": "TEST TAG"}
        response = self.client.post(self.url, data, format="json")

        # El servicio devuelve 400 Bad Request cuando hay un error
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_create_etiqueta_invalid_data(self):
        """Test crear etiqueta con datos inválidos"""
        data = {"etiqueta": ""}  # Etiqueta vacía
        response = self.client.post(self.url, data, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_update_etiqueta_success(self):
        """Test actualizar etiqueta exitosamente"""
        url = f"{self.url}{self.etiqueta.id}/"
        data = {"etiqueta": "UPDATED TAG"}
        response = self.client.put(url, data, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertEqual(response.data["data"]["etiqueta"], "UPDATED TAG")

        # Verificar que se actualizó en la base de datos
        self.etiqueta.refresh_from_db()
        self.assertEqual(self.etiqueta.etiqueta, "UPDATED TAG")

    def test_delete_etiqueta_success(self):
        """Test eliminar etiqueta exitosamente"""
        url = f"{self.url}{self.etiqueta.id}/"
        response = self.client.delete(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(ProductoEtiqueta.objects.filter(id=self.etiqueta.id).exists())

    def test_delete_etiqueta_not_found(self):
        """Test eliminar etiqueta inexistente"""
        url = f"{self.url}999/"
        response = self.client.delete(url)

        # El servicio devuelve 400 Bad Request cuando hay un error
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_search_display_name_success(self):
        """Test búsqueda por display name exitosamente"""
        url = f"{self.url}search_display_name/"
        response = self.client.get(url, {"search": "TEST"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.data, list)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["display_name"], "TEST TAG")

    def test_buscar_success(self):
        """Test búsqueda con serializer exitosamente"""
        url = f"{self.url}buscar/"
        response = self.client.get(url, {"search": "TEST"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("data", response.data)
        self.assertIn("count", response.data)
        self.assertEqual(response.data["count"], 1)
