"""
Tests para el modelo Resolucion.
"""

from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db.models.deletion import RestrictedError
from django.utils import timezone

from ewoa.common.mixins_tests import (
    ForeignKeyMixin,
    ModelTestMixin,
    UniqueTogetherMixin,
)
from ewoa.inventory.models.resoluciones import Resolucion, TipoResolucionChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    ResolucionesFactory,
    TipoDocumentoFactory,
)


@pytest.mark.django_db
class TestResoluciones(ModelTestMixin, ForeignKeyMixin, UniqueTogetherMixin):
    """Tests para el modelo Resolucion."""

    model_class = Resolucion
    factory_class = ResolucionesFactory
    foreign_key_field = "tipo_documento"
    related_factory = TipoDocumentoFactory
    expected_verbose_name = "resolución de facturación"
    expected_verbose_name_plural = "resoluciones de facturación"
    expected_ordering = ["tipo_documento"]

    def unique_together_data(self):
        """Datos para probar unique_together."""
        tipo_documento = TipoDocumentoFactory()
        bodega = BodegaFactory()
        return {
            "tipo_documento": tipo_documento,
            "bodega": bodega,
            "numero_resolucion": "RES-001",
            "fecha_expedicion": "2024-01-01",
            "prefijo_facturacion": "FAC",
        }

    def _create_test_object(self, **kwargs):
        """Crea un objeto de prueba usando la factory."""
        return ResolucionesFactory(**kwargs)

    def test_foreign_key_related_name(self):
        """Prueba el related_name de la foreign key."""
        # Crear el objeto relacionado
        related_obj = self.related_factory()

        # Crear el objeto principal con la foreign key
        obj = self._create_test_object(**{self.foreign_key_field: related_obj})

        # Verificar que se puede acceder desde el objeto relacionado
        related_name = f"{self.model_class._meta.model_name}_set"
        assert hasattr(related_obj, related_name)

        # Verificar que el objeto está en la relación
        related_objects = getattr(related_obj, related_name).all()
        assert obj in related_objects

    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        resolucion = self._create_test_object(numero_resolucion="RES-001")
        assert str(resolucion) == "RES-001"

    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        resolucion = self._create_test_object(numero_resolucion="RES-001")
        expected = f"Resolucion(id={resolucion.id}, numero_resolucion=RES-001, prefijo={resolucion.prefijo_facturacion})"
        assert repr(resolucion) == expected

    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        resolucion = self._create_test_object(numero_resolucion="RES-001")
        assert resolucion.display_name == "RES-001"

    def test_numero_resolucion_required(self):
        """Prueba que numero_resolucion es requerido."""
        with pytest.raises(IntegrityError):
            self._create_test_object(numero_resolucion=None)

    def test_numero_resolucion_max_length(self):
        """Prueba la longitud máxima de numero_resolucion."""
        resolucion = self._create_test_object(numero_resolucion="A" * 20)
        assert len(resolucion.numero_resolucion) == 20

    def test_tipo_default_value(self):
        """Prueba el valor por defecto de tipo."""
        resolucion = self._create_test_object()
        assert resolucion.tipo == TipoResolucionChoices.AUTORIZACIÓN

    def test_tipo_choices(self):
        """Prueba que tipo acepta solo valores válidos."""
        for choice in TipoResolucionChoices:
            resolucion = self._create_test_object(tipo=choice.value)
            assert resolucion.tipo == choice.value

    def test_fecha_expedicion_required(self):
        """Prueba que fecha_expedicion es requerida."""
        with pytest.raises(IntegrityError):
            self._create_test_object(fecha_expedicion=None)

    def test_vigencia_default_value(self):
        """Prueba el valor por defecto de vigencia."""
        resolucion = self._create_test_object()
        assert resolucion.vigencia == 0

    def test_factura_inicial_default_value(self):
        """Prueba el valor por defecto de factura_inicial."""
        resolucion = self._create_test_object()
        assert resolucion.factura_inicial == 0

    def test_factura_inicial_min_value_validator(self):
        """Prueba que factura_inicial no acepta valores negativos."""
        resolucion = self._create_test_object(factura_inicial=-1)
        with pytest.raises(ValidationError):
            resolucion.full_clean()

    def test_factura_final_default_value(self):
        """Prueba el valor por defecto de factura_final."""
        resolucion = self._create_test_object()
        assert resolucion.factura_final == 0

    def test_factura_final_min_value_validator(self):
        """Prueba que factura_final no acepta valores negativos."""
        resolucion = self._create_test_object(factura_final=-1)
        with pytest.raises(ValidationError):
            resolucion.full_clean()

    def test_prefijo_facturacion_max_length(self):
        """Prueba la longitud máxima de prefijo_facturacion."""
        resolucion = self._create_test_object(prefijo_facturacion="A" * 5)
        assert len(resolucion.prefijo_facturacion) == 5

    def test_clave_tecnica_max_length(self):
        """Prueba la longitud máxima de clave_tecnica."""
        resolucion = self._create_test_object(clave_tecnica="A" * 250)
        assert len(resolucion.clave_tecnica) == 250

    def test_fecha_hasta_nullable(self):
        """Prueba que fecha_hasta es nullable."""
        resolucion = self._create_test_object(fecha_hasta=None)
        assert resolucion.fecha_hasta is None

    def test_fecha_hasta_accepts_date(self):
        """Prueba que fecha_hasta acepta una fecha válida."""
        from datetime import date

        fecha = date(2026, 12, 31)
        resolucion = self._create_test_object(fecha_hasta=fecha)
        assert resolucion.fecha_hasta == fecha

    def test_tipo_documento_on_delete_cascade(self):
        """Prueba que tipo_documento tiene CASCADE en delete."""
        resolucion = self._create_test_object()
        tipo_documento = resolucion.tipo_documento
        tipo_documento.delete()

        # Verificar que la resolución también fue eliminada
        with pytest.raises(Resolucion.DoesNotExist):
            Resolucion.objects.get(id=resolucion.id)

    def test_bodega_on_delete_restrict(self):
        """Prueba que bodega tiene RESTRICT en delete."""

        resolucion = self._create_test_object()
        bodega = resolucion.bodega

        with pytest.raises(RestrictedError):
            bodega.delete()

    def test_meta_indexes(self):
        """Prueba que existe índice en tipo_documento."""
        # Verificar que el índice está definido en Meta
        indexes = Resolucion._meta.indexes
        tipo_documento_indexes = [
            idx for idx in indexes if "tipo_documento" in idx.fields
        ]
        assert len(tipo_documento_indexes) > 0

    def test_meta_unique_together(self):
        """Prueba la restricción unique_together."""
        tipo_documento = TipoDocumentoFactory()
        bodega = BodegaFactory()
        numero_resolucion = "RES-001"

        # Crear primera resolución
        self._create_test_object(
            tipo_documento=tipo_documento,
            bodega=bodega,
            numero_resolucion=numero_resolucion,
        )

        # Intentar crear segunda resolución con la misma combinación debe fallar
        with pytest.raises(IntegrityError):
            self._create_test_object(
                tipo_documento=tipo_documento,
                bodega=bodega,
                numero_resolucion=numero_resolucion,
            )

    def test_unique_together_different_combinations_allowed(self):
        """Prueba que diferentes combinaciones son permitidas."""
        # Crear resoluciones con diferentes combinaciones que deben ser permitidas
        resolucion1 = self._create_test_object(numero_resolucion="RES-001")
        resolucion2 = self._create_test_object(numero_resolucion="RES-002")
        resolucion3 = self._create_test_object(numero_resolucion="RES-003")

        # Verificar que se crearon correctamente (diferentes combinaciones)
        assert resolucion1.id != resolucion2.id
        assert resolucion1.id != resolucion3.id
        assert resolucion2.id != resolucion3.id

        # Verificar que tienen diferentes números de resolución
        assert resolucion1.numero_resolucion != resolucion2.numero_resolucion
        assert resolucion1.numero_resolucion != resolucion3.numero_resolucion
        assert resolucion2.numero_resolucion != resolucion3.numero_resolucion

    def test_obtener_columnas_exportar(self):
        """Prueba el método obtener_columnas_exportar."""
        columnas = Resolucion.obtener_columnas_exportar()

        assert len(columnas) == 11

        llaves = [col.llave for col in columnas]
        assert "numero_resolucion" in llaves
        assert "prefijo_facturacion" in llaves
        assert "fecha_hasta" in llaves
        assert "clave_tecnica" in llaves
        assert "tipo_documento.descripcion" in llaves
        assert "bodega.descripcion" in llaves
        assert "fecha_expedicion" in llaves
        assert "vigencia" in llaves
        assert "factura_inicial" in llaves
        assert "factura_final" in llaves
        assert "tipo_display" in llaves

    def test_obtener_campos_importar(self):
        """Prueba el método obtener_campos_importar."""
        campos = Resolucion.obtener_campos_importar()

        # Verificar que hay 10 campos
        assert len(campos) == 10

        # Verificar campos específicos
        llaves = [campo.llave for campo in campos]
        assert "tipo_documento_codigo" in llaves
        assert "bodega_descripcion" in llaves
        assert "numero_resolucion" in llaves
        assert "fecha_expedicion" in llaves
        assert "vigencia" in llaves
        assert "factura_inicial" in llaves
        assert "factura_final" in llaves
        assert "prefijo_facturacion" in llaves
        assert "clave_tecnica" in llaves
        assert "fecha_hasta" in llaves

    def test_foreign_key_related_name_tipo_documento(self):
        """Prueba el related_name de tipo_documento."""
        tipo_documento = TipoDocumentoFactory()
        resolucion = self._create_test_object(tipo_documento=tipo_documento)

        # Verificar que se puede acceder desde tipo_documento
        assert hasattr(tipo_documento, "resolucion_set")
        resoluciones = tipo_documento.resolucion_set.all()
        assert resolucion in resoluciones

    def test_foreign_key_related_name_bodega(self):
        """Prueba el related_name de bodega."""
        bodega = BodegaFactory()
        resolucion = self._create_test_object(bodega=bodega)

        # Verificar que se puede acceder desde bodega
        assert hasattr(bodega, "resolucion_set")
        resoluciones = bodega.resolucion_set.all()
        assert resolucion in resoluciones

    # ===== PRUEBAS DE REGLAS DE NEGOCIO =====
    # NOTA: Estas reglas de negocio deben implementarse en el service layer
    # Los tests aquí documentan las reglas que deben validarse

    @pytest.mark.business_rule
    def test_fecha_expedicion_rango_5_anos_documentacion(self):
        """DOCUMENTACIÓN: Fecha de expedición debe estar dentro del rango de 5 años del sistema."""
        from ewoa.inventory.models.bodega import Bodega

        # Usar bodegas existentes para evitar conflictos de descripción
        bodega, _ = Bodega.objects.get_or_create(
            descripcion="Bodega Test Rango Fechas", defaults={"prefijo": "BOD01"}
        )

        # Casos que DEBEN ser validados en el service layer:
        # 1. Fecha 6 años en el futuro (debe fallar)
        fecha_futuro = date.today() + timedelta(days=6 * 365)
        resolucion_futuro = self._create_test_object(
            fecha_expedicion=fecha_futuro, bodega=bodega
        )
        assert resolucion_futuro.fecha_expedicion == fecha_futuro
        # REGLA: El service layer debe rechazar esta fecha

        # 2. Fecha 6 años en el pasado (debe fallar)
        fecha_pasado = date.today() - timedelta(days=6 * 365)
        resolucion_pasado = self._create_test_object(
            fecha_expedicion=fecha_pasado, bodega=bodega
        )
        assert resolucion_pasado.fecha_expedicion == fecha_pasado
        # REGLA: El service layer debe rechazar esta fecha

        # 3. Fecha en el límite de 5 años (debe ser aceptada)
        fecha_limite = date.today() + timedelta(days=5 * 365)
        resolucion_limite = self._create_test_object(
            fecha_expedicion=fecha_limite, bodega=bodega
        )
        assert resolucion_limite.fecha_expedicion == fecha_limite
        # REGLA: El service layer debe aceptar esta fecha

    @pytest.mark.business_rule
    def test_fecha_expedicion_no_futura_documentacion(self):
        """DOCUMENTACIÓN: Fecha de expedición debe ser menor o igual a la fecha del sistema."""

        # Caso que DEBE ser validado en el service layer:
        # Fecha en el futuro (debe fallar)
        fecha_futuro = date.today() + timedelta(days=1)
        resolucion = self._create_test_object(fecha_expedicion=fecha_futuro)
        assert resolucion.fecha_expedicion == fecha_futuro
        # REGLA: El service layer debe rechazar fechas futuras

    @pytest.mark.business_rule
    def test_resolucion_vigente_documentacion(self):
        """DOCUMENTACIÓN: Resolución debe estar vigente (fecha_expedicion + vigencia > hoy)."""
        from ewoa.inventory.models.bodega import Bodega

        # Usar bodegas únicas para evitar conflictos
        bodega1, _ = Bodega.objects.get_or_create(
            descripcion="Bodega Test Vigente 1", defaults={"prefijo": "BOD02"}
        )
        bodega2, _ = Bodega.objects.get_or_create(
            descripcion="Bodega Test Vigente 2", defaults={"prefijo": "BOD03"}
        )

        # Casos que DEBEN ser validados en el service layer:
        # 1. Resolución vencida (debe fallar)
        fecha_expedicion = date.today() - timedelta(days=2 * 365)
        vigencia = 12  # 12 meses
        resolucion_vencida = self._create_test_object(
            fecha_expedicion=fecha_expedicion,
            vigencia=vigencia,
            bodega=bodega1,
            numero_resolucion="RES-VENCIDA-001",
        )
        assert resolucion_vencida.fecha_expedicion == fecha_expedicion
        assert resolucion_vencida.vigencia == vigencia
        # REGLA: El service layer debe rechazar resoluciones vencidas

        # 2. Resolución vigente (debe ser aceptada)
        fecha_expedicion_vigente = date.today() - timedelta(days=6 * 30)
        vigencia_vigente = 12  # 12 meses
        resolucion_vigente = self._create_test_object(
            fecha_expedicion=fecha_expedicion_vigente,
            vigencia=vigencia_vigente,
            bodega=bodega2,
            numero_resolucion="RES-VIGENTE-001",
        )
        assert resolucion_vigente.fecha_expedicion == fecha_expedicion_vigente
        assert resolucion_vigente.vigencia == vigencia_vigente
        # REGLA: El service layer debe aceptar resoluciones vigentes

    @pytest.mark.business_rule
    def test_numero_resolucion_unico_por_tipo_documento_documentacion(self):
        """DOCUMENTACIÓN: Número de resolución debe ser único (unique=True en el modelo)."""
        from django.db import transaction

        tipo_documento1 = TipoDocumentoFactory()
        tipo_documento2 = TipoDocumentoFactory()
        numero_resolucion1 = "RES-2024-001"
        numero_resolucion2 = "RES-2024-002"

        # Casos que DEBEN ser validados:
        # 1. Crear resolución con tipo_documento1
        resolucion1 = self._create_test_object(
            tipo_documento=tipo_documento1, numero_resolucion=numero_resolucion1
        )

        # 2. Intentar crear otra resolución con el mismo número (debe fallar por unique=True)
        try:
            with transaction.atomic():
                self._create_test_object(
                    tipo_documento=tipo_documento1, numero_resolucion=numero_resolucion1
                )
            assert False, "Debería haber lanzado IntegrityError"
        except IntegrityError:
            pass  # Esperado

        # 3. Crear resolución con diferente número y tipo de documento (debe ser aceptado)
        resolucion2 = self._create_test_object(
            tipo_documento=tipo_documento2, numero_resolucion=numero_resolucion2
        )
        assert resolucion1.id != resolucion2.id
        assert resolucion1.tipo_documento != resolucion2.tipo_documento
        assert resolucion1.numero_resolucion != resolucion2.numero_resolucion

    @pytest.mark.business_rule
    def test_resolucion_unica_por_bodega_tipo_fecha_documentacion(self):
        """DOCUMENTACIÓN: No puede haber resolución duplicada para bodega, tipo de documento y fecha."""

        tipo_documento = TipoDocumentoFactory()
        bodega1 = BodegaFactory()
        bodega2 = BodegaFactory()
        fecha_expedicion = date(2024, 1, 15)

        # Casos que DEBEN ser validados en el service layer:
        # 1. Misma bodega, tipo y fecha (debe fallar)
        resolucion1 = self._create_test_object(
            tipo_documento=tipo_documento,
            bodega=bodega1,
            fecha_expedicion=fecha_expedicion,
            numero_resolucion="RES-001",
        )
        # REGLA: El service layer debe rechazar duplicados de bodega+tipo+fecha

        # 2. Diferente bodega, mismo tipo y fecha (debe ser aceptado)
        resolucion2 = self._create_test_object(
            tipo_documento=tipo_documento,
            bodega=bodega2,
            fecha_expedicion=fecha_expedicion,
            numero_resolucion="RES-002",
        )
        assert resolucion1.id != resolucion2.id
        assert resolucion1.bodega != resolucion2.bodega
        assert resolucion1.tipo_documento == resolucion2.tipo_documento
        assert resolucion1.fecha_expedicion == resolucion2.fecha_expedicion
        # REGLA: El service layer debe aceptar diferente bodega con mismo tipo y fecha

    # ===== PRUEBAS DE CASOS DE USO =====

    @pytest.mark.usecase
    def test_crear_resolucion_completa(self):
        """Prueba crear una resolución con todos los campos."""
        tipo_documento = TipoDocumentoFactory()
        bodega = BodegaFactory()

        resolucion = self._create_test_object(
            tipo_documento=tipo_documento,
            bodega=bodega,
            numero_resolucion="RES-2024-001",
            tipo=TipoResolucionChoices.AUTORIZACIÓN,
            fecha_expedicion=timezone.now().date(),
            vigencia=12,
            factura_inicial=1,
            factura_final=1000,
            prefijo_facturacion="FAC",
            clave_tecnica="abc123def456789",
            fecha_hasta=date(2026, 6, 15),
        )

        assert resolucion.tipo_documento == tipo_documento
        assert resolucion.bodega == bodega
        assert resolucion.numero_resolucion == "RES-2024-001"
        assert resolucion.tipo == TipoResolucionChoices.AUTORIZACIÓN
        assert resolucion.vigencia == 12
        assert resolucion.factura_inicial == 1
        assert resolucion.factura_final == 1000
        assert resolucion.prefijo_facturacion == "FAC"
        assert resolucion.clave_tecnica == "abc123def456789"
        assert resolucion.fecha_hasta == date(2026, 6, 15)

    @pytest.mark.usecase
    def test_resolucion_sin_tipo_documento_bodega(self):
        """Prueba crear resolución sin tipo_documento ni bodega."""
        resolucion = self._create_test_object(
            tipo_documento=None, bodega=None, numero_resolucion="RES-2024-002"
        )

        assert resolucion.tipo_documento is None
        assert resolucion.bodega is None
        assert resolucion.numero_resolucion == "RES-2024-002"

    @pytest.mark.usecase
    def test_validacion_factura_inicial_mayor_final(self):
        """Prueba que se puede crear resolución con factura_inicial > factura_final."""
        # Django no valida esto automáticamente, es responsabilidad del negocio
        resolucion = self._create_test_object(factura_inicial=1000, factura_final=500)

        assert resolucion.factura_inicial == 1000
        assert resolucion.factura_final == 500
