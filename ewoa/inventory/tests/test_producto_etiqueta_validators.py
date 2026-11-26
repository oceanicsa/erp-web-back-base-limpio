"""
Tests para ProductoEtiquetaValidator
"""

from django.contrib.auth.models import AnonymousUser, Permission
from django.test import TestCase

from ewoa.inventory.errors.errores_producto_etiqueta import (
    ProductoEtiquetaAlreadyExistsError,
    ProductoEtiquetaInUseError,
    ProductoEtiquetaNotFoundError,
    ProductoEtiquetaPermissionError,
    ProductoEtiquetaRequiredFieldError,
)
from ewoa.inventory.models.productos import Producto, ProductoEtiqueta
from ewoa.inventory.tests.factories import (
    DianIbuaTarifaFactory,
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    GrupoFactory,
    SubgrupoFactory,
    TipoDeInventarioFactory,
    UnidadDeMedidaFactory,
)
from ewoa.inventory.validators.producto_etiqueta_validator import (
    ProductoEtiquetaValidator,
)
from ewoa.users.models import User


class ProductoEtiquetaValidatorTestCase(TestCase):
    """Tests para ProductoEtiquetaValidator"""

    def setUp(self):
        """Configurar datos de prueba"""
        self.user = User.objects.create_user(
            username="testuser", email="test@example.com", password="testpass123"
        )
        # Asignar permisos necesarios para ProductoEtiqueta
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
        self.etiqueta = ProductoEtiqueta.objects.create(etiqueta="TEST TAG")

    def test_validate_permissions_authenticated_user(self):
        """Test validar permisos de usuario autenticado"""
        # No debería lanzar excepción
        ProductoEtiquetaValidator.validate_permissions(self.user, "read")

    def test_validate_permissions_unauthenticated_user(self):
        """Test validar permisos de usuario no autenticado"""
        anonymous_user = AnonymousUser()

        with self.assertRaises(ProductoEtiquetaPermissionError):
            ProductoEtiquetaValidator.validate_permissions(anonymous_user, "read")

    def test_validate_unique_etiqueta_new(self):
        """Test validar etiqueta única nueva"""
        # No debería lanzar excepción
        ProductoEtiquetaValidator.validate_unique_etiqueta("NEW TAG")

    def test_validate_unique_etiqueta_duplicate(self):
        """Test validar etiqueta duplicada"""
        with self.assertRaises(ProductoEtiquetaAlreadyExistsError):
            ProductoEtiquetaValidator.validate_unique_etiqueta("TEST TAG")

    def test_validate_unique_etiqueta_exclude_id(self):
        """Test validar etiqueta única excluyendo ID"""
        # No debería lanzar excepción (excluyendo la misma etiqueta)
        ProductoEtiquetaValidator.validate_unique_etiqueta(
            "TEST TAG", exclude_id=self.etiqueta.id
        )

    def test_validate_etiqueta_exists_success(self):
        """Test validar etiqueta existente exitosamente"""
        # No debería lanzar excepción
        ProductoEtiquetaValidator.validate_etiqueta_exists(self.etiqueta.id)

    def test_validate_etiqueta_exists_not_found(self):
        """Test validar etiqueta inexistente"""
        with self.assertRaises(ProductoEtiquetaNotFoundError):
            ProductoEtiquetaValidator.validate_etiqueta_exists(999)

    def test_validate_not_in_use_success(self):
        """Test validar etiqueta no en uso exitosamente"""
        # No debería lanzar excepción
        ProductoEtiquetaValidator.validate_not_in_use(self.etiqueta)

    def test_validate_not_in_use_in_use(self):
        """Test validar etiqueta en uso"""
        # Crear un producto que use la etiqueta
        grupo = GrupoFactory()
        subgrupo = SubgrupoFactory()
        tipo_inventario = TipoDeInventarioFactory()
        unidad_medida = UnidadDeMedidaFactory()
        tarifa_iva = DianTarifaIvaFactory()
        tarifa_inc = DianTarifaIncFactory()
        ibua_impuesto = DianIbuaTarifaFactory()
        tarifa_ibua = ibua_impuesto

        producto = Producto.objects.create(
            codigo="TEST001",
            descripcion="Test Product",
            grupo=grupo,
            subgrupo=subgrupo,
            tipo_inventario=tipo_inventario,
            unidad_medida=unidad_medida,
            tarifa_iva=tarifa_iva,
            tarifa_inc=tarifa_inc,
            tarifa_ibua=tarifa_ibua,
        )
        producto.etiquetas.add(self.etiqueta)

        with self.assertRaises(ProductoEtiquetaInUseError):
            ProductoEtiquetaValidator.validate_not_in_use(self.etiqueta)
