# Guía Completa: Pruebas Unitarias Dinámicas con Mixins

Esta guía te enseña cómo crear pruebas unitarias reutilizables y dinámicas para modelos Django usando mixins, basada en el ejemplo del modelo `Grupo`.

## 📋 Tabla de Contenidos

1. [Conceptos Básicos](#conceptos-básicos)
2. [Estructura del Proyecto](#estructura-del-proyecto)
3. [Paso 1: Creando los Mixins Base](#paso-1-creando-los-mixins-base)
4. [Paso 2: Creando el Factory](#paso-2-creando-el-factory)
5. [Paso 3: Implementando la Clase de Prueba](#paso-3-implementando-la-clase-de-prueba)
6. [Paso 4: Configuración de pytest](#paso-4-configuración-de-pytest)
7. [Paso 5: Ejecutando las Pruebas](#paso-5-ejecutando-las-pruebas)
8. [Casos Especiales y Sobrescritura](#casos-especiales-y-sobrescritura)
9. [Mejores Prácticas](#mejores-prácticas)
10. [Troubleshooting](#troubleshooting)

## Conceptos Básicos

### ¿Qué son los Mixins de Prueba?
Los mixins son clases reutilizables que contienen métodos de prueba comunes que pueden ser heredados por múltiples clases de prueba. Esto evita duplicar código y garantiza consistencia.

### ¿Por qué usar Pruebas Dinámicas?
- **DRY (Don't Repeat Yourself)**: Evita duplicar código de prueba
- **Consistencia**: Todas las pruebas siguen el mismo patrón
- **Mantenibilidad**: Cambios en un mixin se aplican a todas las pruebas
- **Escalabilidad**: Fácil agregar nuevos modelos con pruebas similares

## Estructura del Proyecto

```
ewoa/
├── common/
│   └── mixins_tests.py          # Mixins reutilizables
├── inventory/
│   ├── models/
│   │   └── grupo.py             # Modelo a probar
│   └── tests/
│       ├── __init__.py
│       ├── factories.py         # Factories para crear datos de prueba
│       └── test_grupo.py        # Clase de prueba específica
└── conftest.py                  # Configuración global de pytest
```

## Paso 1: Creando los Mixins Base

### 1.1 Crear el archivo de mixins

**Archivo: `ewoa/common/mixins_tests.py`**

```python
"""
Mixins reutilizables para pruebas unitarias de modelos Django.
"""
import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.utils import timezone
from decimal import Decimal
from datetime import timedelta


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
        assert self.model_class._meta.verbose_name_plural == self.expected_verbose_name_plural

    @pytest.mark.meta
    def test_ordering(self):
        """Prueba que el ordering está configurado correctamente."""
        actual_ordering = list(self.model_class._meta.ordering)
        assert actual_ordering == self.expected_ordering

    @pytest.mark.meta
    def test_meta_ordering(self):
        """Prueba la configuración de Meta.ordering."""
        if self.expected_ordering:
            assert self.model_class._meta.ordering == tuple(self.expected_ordering)
        else:
            assert self.model_class._meta.ordering == ()


class DescripcionFieldMixin:
    """Mixin para modelos que tienen campo descripcion."""

    @pytest.mark.field
    def test_descripcion_required(self):
        """Prueba que el campo descripcion es requerido."""
        with pytest.raises(ValidationError):
            obj = self.model_class(descripcion="")
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_max_length(self):
        """Prueba que el campo descripcion respeta max_length."""
        long_description = "x" * 256  # Asumiendo max_length=255
        obj = self._create_test_object(descripcion=long_description)
        
        with pytest.raises(ValidationError):
            obj.full_clean()

    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Prueba que la representación string usa descripcion."""
        obj = self._create_test_object(descripcion="Test Descripción")
        assert str(obj) == "Test Descripción"

    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Prueba que display_name retorna la descripcion."""
        obj = self._create_test_object(descripcion="Test Descripción")
        assert obj.display_name == "Test Descripción"


class TimestampsMixin:
    """Mixin para modelos que tienen campos created_at y updated_at."""

    @pytest.mark.field
    def test_created_at_auto_set(self):
        """Prueba que created_at se establece automáticamente."""
        obj = self._create_test_object()
        assert obj.created_at is not None
        assert abs((timezone.now() - obj.created_at).total_seconds()) < 5

    @pytest.mark.field
    def test_updated_at_auto_set(self):
        """Prueba que updated_at se establece automáticamente."""
        obj = self._create_test_object()
        assert obj.updated_at is not None
        assert abs((timezone.now() - obj.updated_at).total_seconds()) < 5

    @pytest.mark.field
    def test_updated_at_changes_on_save(self):
        """Prueba que updated_at cambia cuando se guarda el objeto."""
        obj = self._create_test_object()
        original_updated_at = obj.updated_at
        
        # Esperar un momento para asegurar diferencia en timestamp
        import time
        time.sleep(0.1)
        
        obj.save()
        assert obj.updated_at > original_updated_at


class UniqueTogetherMixin:
    """Mixin para modelos que tienen unique_together constraints."""
    
    # Esta propiedad debe ser definida en cada clase de prueba
    unique_together_data = None

    @pytest.mark.field
    def test_unique_together_constraint(self):
        """Prueba que la restricción unique_together funciona."""
        # Obtener datos para la prueba
        data = (
            self.unique_together_data() 
            if callable(self.unique_together_data) 
            else self.unique_together_data
        )
        
        # Crear primer objeto
        self.model_class.objects.create(**data)
        
        # Intentar crear segundo objeto con mismos valores debe fallar
        with pytest.raises(IntegrityError):
            self.model_class.objects.create(**data)
```

### 1.2 ¿Por qué usar pytest.mark?

Los decoradores `@pytest.mark.field`, `@pytest.mark.meta`, etc., permiten:
- **Organizar pruebas por categorías**
- **Ejecutar solo ciertos tipos de pruebas**: `pytest -m field`
- **Filtrar pruebas**: `pytest -m "not meta"`
- **Mejor reporte y organización**

## Paso 2: Creando el Factory

### 2.1 Instalar Factory Boy

```bash
pip install factory-boy
```

### 2.2 Crear el Factory

**Archivo: `ewoa/inventory/tests/factories.py`**

```python
"""
Factories para crear datos de prueba para modelos de inventory.
"""
import factory
from django.utils import timezone
from ewoa.inventory.models import Grupo


class GrupoFactory(factory.django.DjangoModelFactory):
    """Factory para crear instancias de Grupo."""
    
    class Meta:
        model = Grupo
    
    # Campos básicos
    descripcion = factory.Sequence(lambda n: f"Grupo {n}")
    
    # Campos con timestamps (si los tiene)
    created_at = factory.LazyFunction(timezone.now)
    updated_at = factory.LazyFunction(timezone.now)
    
    # Campos booleanos (si los tiene)
    activo = True


# Ejemplo para modelo más complejo con ForeignKey
class SubgrupoFactory(factory.django.DjangoModelFactory):
    """Factory para crear instancias de Subgrupo."""
    
    class Meta:
        model = Subgrupo
    
    descripcion = factory.Sequence(lambda n: f"Subgrupo {n}")
    grupo = factory.SubFactory(GrupoFactory)  # Relación ForeignKey
    created_at = factory.LazyFunction(timezone.now)
    updated_at = factory.LazyFunction(timezone.now)
```

### 2.3 Técnicas Avanzadas de Factory

```python
# Para campos únicos
codigo = factory.Sequence(lambda n: f"COD{n:03d}")

# Para campos decimales
porcentaje = factory.LazyFunction(lambda: Decimal("10.50"))

# Para campos con opciones
estado = factory.Iterator(['activo', 'inactivo', 'pendiente'])

# Para fechas específicas
fecha_creacion = factory.LazyFunction(
    lambda: timezone.now().date()
)

# Para relaciones con parámetros
grupo = factory.SubFactory(
    GrupoFactory, 
    descripcion="Grupo Especial"
)
```

## Paso 3: Implementando la Clase de Prueba

### 3.1 Estructura Básica

**Archivo: `ewoa/inventory/tests/test_grupo.py`**

```python
"""
Pruebas unitarias para el modelo Grupo.
"""
import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from ewoa.inventory.models import Grupo
from ewoa.inventory.tests.factories import GrupoFactory
from ewoa.common.mixins_tests import (
    ModelTestMixin,
    DescripcionFieldMixin, 
    TimestampsMixin,
)


@pytest.mark.django_db
class TestGrupo(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
):
    """Pruebas para el modelo Grupo."""
    
    # Configuración para ModelTestMixin
    model_class = Grupo
    expected_verbose_name = "grupo"
    expected_verbose_name_plural = "grupos"
    expected_ordering = ["descripcion"]
    
    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return GrupoFactory(**kwargs)
    
    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====
    
    @pytest.mark.field
    def test_descripcion_unique(self):
        """Prueba que descripcion es único."""
        GrupoFactory(descripcion="Grupo Único")
        
        with pytest.raises(IntegrityError):
            GrupoFactory(descripcion="Grupo Único")
    
    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        grupo = GrupoFactory(descripcion="Mi Grupo")
        assert str(grupo) == "Mi Grupo"
    
    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        grupo = GrupoFactory(descripcion="Mi Grupo")
        expected_repr = f"<Grupo: Mi Grupo>"
        assert repr(grupo) == expected_repr
    
    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        grupo = GrupoFactory(descripcion="Mi Grupo")
        assert grupo.display_name == "Mi Grupo"
    
    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS (si aplica) =====
    
    @pytest.mark.method
    def test_obtener_columnas_exportar(self):
        """Prueba el método obtener_columnas_exportar."""
        grupo = GrupoFactory()
        columnas = grupo.obtener_columnas_exportar()
        
        assert len(columnas) == 2  # descripcion, created_at
        
        # Verificar columna descripcion
        col_descripcion = next(
            col for col in columnas if col.llave == "descripcion"
        )
        assert col_descripcion.titulo == "Descripción"
        assert col_descripcion.tipo == str
    
    @pytest.mark.method
    def test_obtener_campos_importar(self):
        """Prueba el método obtener_campos_importar."""
        grupo = GrupoFactory()
        campos = grupo.obtener_campos_importar()
        
        assert len(campos) == 1  # Solo descripcion es importable
        
        campo_descripcion = next(
            campo for campo in campos if campo.llave == "descripcion"
        )
        assert campo_descripcion.titulo == "Descripción"
        assert campo_descripcion.requerido is True
    
    # ===== PRUEBAS DE METADATOS =====
    
    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert Grupo._meta.app_label == "inventory"
    
    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert Grupo._meta.verbose_name == "grupo"
        assert Grupo._meta.verbose_name_plural == "grupos"


# ===== FIXTURES ADICIONALES =====

@pytest.fixture
def grupo():
    """Fixture para crear un grupo de prueba."""
    return GrupoFactory()


@pytest.fixture
def multiple_grupos():
    """Fixture para crear múltiples grupos."""
    return GrupoFactory.create_batch(5)
```

### 3.2 Orden de Herencia Importante

```python
class TestGrupo(
    ModelTestMixin,        # Siempre primero
    DescripcionFieldMixin, # Mixins específicos
    TimestampsMixin,       # En orden lógico
):
```

**¿Por qué este orden?**
- `ModelTestMixin` primero porque define métodos base
- Mixins específicos después en orden lógico
- Python usa MRO (Method Resolution Order) de izquierda a derecha

## Paso 4: Configuración de pytest

### 4.1 Archivo pytest.ini

**Archivo: `pytest.ini`**

```ini
[tool:pytest]
DJANGO_SETTINGS_MODULE = config.settings.test
addopts = 
    --ds=config.settings.test 
    --reuse-db 
    --verbose 
    --tb=short 
    --disable-warnings
python_files = tests.py test_*.py *_tests.py
python_classes = Test*
python_functions = test_*
markers =
    field: Pruebas de campos de modelo
    method: Pruebas de métodos de modelo  
    meta: Pruebas de metadatos de modelo
    relationship: Pruebas de relaciones entre modelos
    integration: Pruebas de integración
    slow: Pruebas que toman mucho tiempo
```

### 4.2 Configuración Global

**Archivo: `ewoa/conftest.py`**

```python
"""
Configuración global de pytest para el proyecto.
"""
import pytest
from django.test import TestCase
from django.contrib.auth import get_user_model

# Importar modelos necesarios para que pytest los encuentre
from ewoa.inventory.models import Grupo, Subgrupo
from ewoa.common.models.pais import Pais

User = get_user_model()


@pytest.fixture(scope='session')
def django_db_setup():
    """Configuración de base de datos para pruebas."""
    pass


@pytest.fixture
def user():
    """Fixture para crear un usuario de prueba."""
    return User.objects.create_user(
        username='testuser',
        email='test@example.com',
        password='testpass123'
    )


@pytest.fixture
def admin_user():
    """Fixture para crear un usuario administrador."""
    return User.objects.create_superuser(
        username='admin',
        email='admin@example.com', 
        password='adminpass123'
    )
```

## Paso 5: Ejecutando las Pruebas

### 5.1 Comandos Básicos

```bash
# Ejecutar todas las pruebas
docker-compose -f local.yml exec django python -m pytest

# Ejecutar solo pruebas del modelo Grupo
docker-compose -f local.yml exec django python -m pytest ewoa/inventory/tests/test_grupo.py

# Ejecutar con verbose para ver cada prueba
docker-compose -f local.yml exec django python -m pytest -v

# Ejecutar solo pruebas de campos
docker-compose -f local.yml exec django python -m pytest -m field

# Ejecutar excluyendo pruebas lentas
docker-compose -f local.yml exec django python -m pytest -m "not slow"
```

### 5.2 Comandos Avanzados

```bash
# Ejecutar con coverage
docker-compose -f local.yml exec django python -m pytest --cov=ewoa

# Ejecutar en paralelo (más rápido)
docker-compose -f local.yml exec django python -m pytest -n auto

# Ejecutar solo pruebas que fallaron la última vez
docker-compose -f local.yml exec django python -m pytest --lf

# Parar en el primer error
docker-compose -f local.yml exec django python -m pytest -x

# Mostrar las 10 pruebas más lentas
docker-compose -f local.yml exec django python -m pytest --durations=10
```

### 5.3 Salida Esperada

```
Test session starts (platform: linux, Python 3.12.2, pytest 8.0.2)
django: version: 4.2.24, settings: config.settings.test
collected 15 items

ewoa/inventory/tests/test_grupo.py::TestGrupo::test_verbose_name ✓      6%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_verbose_name_plural ✓  13%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_ordering ✓          20%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_descripcion_required ✓  26%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_descripcion_max_length ✓  33%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_descripcion_str_representation ✓  40%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_created_at_auto_set ✓  46%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_updated_at_auto_set ✓  53%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_descripcion_unique ✓  60%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_str_representation ✓  66%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_display_name_property ✓  73%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_obtener_columnas_exportar ✓  80%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_meta_app_label ✓     86%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_meta_verbose_names ✓  93%
ewoa/inventory/tests/test_grupo.py::TestGrupo::test_meta_ordering ✓     100%

Results (0.45s):
    15 passed
```

## Casos Especiales y Sobrescritura

### 6.1 Modelos con Campos Únicos Complejos

```python
class TestSubgrupo(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
    UniqueTogetherMixin,
):
    """Pruebas para Subgrupo con unique_together."""
    
    model_class = Subgrupo
    expected_verbose_name = "subgrupo"
    expected_verbose_name_plural = "subgrupos"
    expected_ordering = ["grupo", "descripcion"]
    
    def _create_test_object(self, **kwargs):
        """Crear subgrupo con grupo requerido."""
        if "grupo" not in kwargs:
            kwargs["grupo"] = GrupoFactory()
        return SubgrupoFactory(**kwargs)
    
    @pytest.fixture
    def unique_together_data(self):
        """Datos para probar unique_together."""
        grupo = GrupoFactory()
        return {
            "grupo": grupo,
            "descripcion": "Test Subgrupo"
        }
    
    # Sobrescribir prueba de unique_together para casos complejos
    @pytest.mark.field
    def test_unique_together_constraint(self):
        """Prueba unique_together específica para Subgrupo."""
        grupo = GrupoFactory()
        
        # Crear primer subgrupo
        SubgrupoFactory(grupo=grupo, descripcion="Test Subgrupo")
        
        # Intentar crear segundo con mismos valores debe fallar
        with pytest.raises(IntegrityError):
            SubgrupoFactory(grupo=grupo, descripcion="Test Subgrupo")
    
    @pytest.mark.field
    def test_different_grupos_same_descripcion_allowed(self):
        """Prueba que misma descripción en diferentes grupos está permitida."""
        grupo1 = GrupoFactory()
        grupo2 = GrupoFactory()
        
        # Esto debe funcionar sin errores
        SubgrupoFactory(grupo=grupo1, descripcion="Mismo Nombre")
        SubgrupoFactory(grupo=grupo2, descripcion="Mismo Nombre")
```

### 6.2 Modelos con Formatos Especiales de __str__

```python
class TestDianTasaIva(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
):
    """Pruebas para DianTasaIva con formato especial."""
    
    # Configuración normal...
    
    # Sobrescribir métodos que no aplican
    @pytest.mark.field
    def test_descripcion_str_representation(self):
        """Sobrescribir para formato especial de DianTasaIva."""
        obj = DianTarifaIvaFactory(descripcion="Test IVA")
        # DianTasaIva tiene formato "descripcion (porcentaje%)"
        expected_str = f"Test IVA ({obj.porcentaje}%)"
        assert str(obj) == expected_str
    
    @pytest.mark.field
    def test_descripcion_display_name(self):
        """Sobrescribir para formato especial."""
        obj = DianTarifaIvaFactory(descripcion="Test IVA")
        expected_display = f"Test IVA ({obj.porcentaje}%)"
        assert obj.display_name == expected_display
```

### 6.3 Modelos sin Ciertos Campos

```python
class TestModeloSinTimestamps(
    ModelTestMixin,
    DescripcionFieldMixin,
    # NO incluir TimestampsMixin
):
    """Modelo que no tiene campos created_at/updated_at."""
    
    # Solo incluir los mixins que aplican
    pass
```

## Mejores Prácticas

### 7.1 Organización de Archivos

```
tests/
├── __init__.py
├── conftest.py              # Fixtures globales
├── factories.py             # Todos los factories
├── test_models/             # Pruebas de modelos por módulo
│   ├── __init__.py
│   ├── test_grupo.py
│   ├── test_subgrupo.py
│   └── test_tasa_impuestos.py
├── test_views/              # Pruebas de vistas
│   ├── __init__.py
│   └── test_grupo_views.py
└── test_services/           # Pruebas de servicios
    ├── __init__.py
    └── test_grupo_services.py
```

### 7.2 Naming Conventions

```python
# Clases de prueba
class TestModelName:

# Métodos de prueba
def test_field_validation():
def test_method_behavior():
def test_edge_case_scenario():

# Fixtures
@pytest.fixture
def model_instance():

# Factories
class ModelNameFactory:
```

### 7.3 Markers Útiles

```python
@pytest.mark.django_db          # Para pruebas que usan DB
@pytest.mark.parametrize        # Para pruebas con múltiples valores
@pytest.mark.skip               # Saltar prueba temporalmente
@pytest.mark.skipif             # Saltar bajo condiciones
@pytest.mark.xfail              # Se espera que falle
@pytest.mark.slow               # Prueba lenta
```

### 7.4 Ejemplo con Parametrize

```python
@pytest.mark.parametrize("descripcion,expected_valid", [
    ("Descripción válida", True),
    ("", False),  # Vacía
    ("x" * 256, False),  # Muy larga
    ("Descripción con números 123", True),
    ("Descripción con símbolos @#$", True),
])
def test_descripcion_validation(self, descripcion, expected_valid):
    """Prueba validación de descripción con múltiples casos."""
    if expected_valid:
        obj = self._create_test_object(descripcion=descripcion)
        obj.full_clean()  # No debe lanzar excepción
    else:
        with pytest.raises(ValidationError):
            obj = self._create_test_object(descripcion=descripcion)
            obj.full_clean()
```

## Troubleshooting

### 8.1 Errores Comunes

#### Error: "Fixture 'unique_together_data' called directly"

```python
# ❌ Incorrecto
def test_unique_together_constraint(self):
    data = self.unique_together_data()  # Error si es fixture

# ✅ Correcto
def test_unique_together_constraint(self):
    data = (
        self.unique_together_data() 
        if callable(self.unique_together_data) 
        else self.unique_together_data
    )
```

#### Error: "IntegrityError: null value violates not-null constraint"

```python
# ❌ El factory no proporciona campos requeridos
def _create_test_object(self, **kwargs):
    return MyModelFactory(**kwargs)

# ✅ Asegurar campos requeridos
def _create_test_object(self, **kwargs):
    if "required_field" not in kwargs:
        kwargs["required_field"] = "default_value"
    return MyModelFactory(**kwargs)
```

#### Error: "AssertionError: assert 'actual' == 'expected'"

```python
# ❌ Formato incorrecto esperado
assert str(obj) == "Simple Description"

# ✅ Verificar formato real del modelo
# Si el modelo tiene __str__ = f"{descripcion} ({codigo})"
assert str(obj) == f"Simple Description ({obj.codigo})"
```

### 8.2 Debugging Tips

```python
# Imprimir valores para debug
def test_debug_values(self):
    obj = self._create_test_object()
    print(f"str(obj): {str(obj)}")
    print(f"repr(obj): {repr(obj)}")
    print(f"Meta ordering: {obj._meta.ordering}")
    assert False  # Para que se impriman los valores
```

### 8.3 Configuración de IDE

#### VS Code settings.json

```json
{
    "python.testing.pytestEnabled": true,
    "python.testing.pytestArgs": [
        "--ds=config.settings.test",
        "--reuse-db"
    ],
    "python.testing.autoTestDiscoverOnSaveEnabled": true
}
```

## Resumen

### Ventajas de este Enfoque

1. **Reutilización**: Un mixin se usa en múltiples modelos
2. **Consistencia**: Todas las pruebas siguen el mismo patrón
3. **Mantenibilidad**: Cambios en un lugar se propagan automáticamente
4. **Escalabilidad**: Fácil agregar nuevos modelos
5. **Cobertura**: Garantiza que todos los aspectos se prueben

### Pasos para Nuevo Modelo

1. **Crear Factory** en `factories.py`
2. **Identificar Mixins** que aplican al modelo
3. **Crear Clase de Prueba** heredando mixins apropiados
4. **Implementar `_create_test_object()`**
5. **Sobrescribir métodos** que no aplican
6. **Agregar pruebas específicas** del modelo
7. **Ejecutar y verificar** todas las pruebas pasan

### Ejemplo Rápido para Nuevo Modelo

```python
# 1. Factory
class NuevoModeloFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = NuevoModelo
    descripcion = factory.Sequence(lambda n: f"Nuevo {n}")

# 2. Clase de prueba
@pytest.mark.django_db
class TestNuevoModelo(
    ModelTestMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
):
    model_class = NuevoModelo
    expected_verbose_name = "nuevo modelo"
    expected_verbose_name_plural = "nuevos modelos"
    expected_ordering = ["descripcion"]
    
    def _create_test_object(self, **kwargs):
        return NuevoModeloFactory(**kwargs)
```

¡Y listo! Con este enfoque puedes crear pruebas unitarias completas y robustas para cualquier modelo Django de forma rápida y consistente. 🚀

---

**¿Preguntas frecuentes?**
- ¿Cómo agregar un nuevo tipo de campo? → Crear un nuevo mixin
- ¿Cómo manejar relaciones complejas? → Usar SubFactory y sobrescribir métodos
- ¿Cómo probar métodos personalizados? → Agregar pruebas específicas en la clase
- ¿Cómo organizar muchos modelos? → Usar subdirectorios por app/módulo
