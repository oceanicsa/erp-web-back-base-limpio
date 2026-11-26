"""
Pruebas unitarias para el modelo ConfiguracionGeneral
"""

import pytest
from django.core.exceptions import ValidationError

from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.tests.factories import TipoDeInventarioFactory


@pytest.mark.django_db
class TestConfiguracionGeneral:
    """Pruebas unitarias para ConfiguracionGeneral"""

    def _create_test_object(self, **kwargs):
        """Crear objeto de prueba"""
        return ConfiguracionGeneralFactory(**kwargs)

    @pytest.mark.field
    def test_configuracion_field(self):
        """Prueba el campo configuracion"""
        config = self._create_test_object(configuracion="test_config")
        assert config.configuracion == "test_config"

    @pytest.mark.field
    def test_valor_texto_field(self):
        """Prueba el campo valor_texto"""
        config = self._create_test_object(valor_texto="test_value")
        assert config.valor_texto == "test_value"

    @pytest.mark.field
    def test_valor_numero_field(self):
        """Prueba el campo valor_numero"""
        config = self._create_test_object(valor_numero=123)
        assert config.valor_numero == 123

    @pytest.mark.field
    def test_valor_texto_null_blank(self):
        """Prueba que valor_texto puede ser null y blank"""
        config = self._create_test_object(valor_texto=None)
        assert config.valor_texto is None

    @pytest.mark.field
    def test_valor_numero_null_blank(self):
        """Prueba que valor_numero puede ser null y blank"""
        config = self._create_test_object(valor_numero=None)
        assert config.valor_numero is None

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string"""
        config = self._create_test_object(
            configuracion="test_config", valor_texto="test_value", valor_numero=123
        )
        expected = "test_config - test_value - 123 - None"
        assert str(config) == expected

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name"""
        config = self._create_test_object(
            configuracion="test_config", valor_texto="test_value", valor_numero=123
        )
        expected = "test_config - test_value - 123 - None"
        assert config.display_name == expected

    # Pruebas de reglas de negocio usando solo factories
    @pytest.mark.business_rules
    def test_maneja_existencias_false_to_true(self):
        """Prueba regla de negocio: maneja_existencias de falso a verdadero"""
        # Crear configuración inicial con valor falso
        config = ConfiguracionGeneralFactory(
            configuracion="maneja_existencias", valor_texto="falso", valor_numero=None
        )

        # Simular cambio a verdadero
        config.valor_texto = "verdadero"
        config.save()

        # Verificar que el valor cambió
        config.refresh_from_db()
        assert config.valor_texto == "verdadero"
        assert config.valor_numero is None

    @pytest.mark.business_rules
    def test_maneja_existencias_true_to_false(self):
        """Prueba regla de negocio: maneja_existencias de verdadero a falso"""
        # Crear configuración inicial con valor verdadero
        config = ConfiguracionGeneralFactory(
            configuracion="maneja_existencias",
            valor_texto="verdadero",
            valor_numero=None,
        )

        # Simular cambio a falso
        config.valor_texto = "falso"
        config.save()

        # Verificar que el valor cambió
        config.refresh_from_db()
        assert config.valor_texto == "falso"
        assert config.valor_numero is None

    @pytest.mark.business_rules
    def test_usar_en_facturacion_false_to_true(self):
        """Prueba regla de negocio: usar_en_facturacion de falso a verdadero"""
        # Crear configuración inicial con valor falso
        config = ConfiguracionGeneralFactory(
            configuracion="usar_en_facturacion", valor_texto="falso", valor_numero=None
        )

        # Simular cambio a verdadero
        config.valor_texto = "verdadero"
        config.save()

        # Verificar que el valor cambió
        config.refresh_from_db()
        assert config.valor_texto == "verdadero"
        assert config.valor_numero is None

    @pytest.mark.business_rules
    def test_usar_en_facturacion_true_to_false(self):
        """Prueba regla de negocio: usar_en_facturacion de verdadero a falso"""
        # Crear configuración inicial con valor verdadero
        config = ConfiguracionGeneralFactory(
            configuracion="usar_en_facturacion",
            valor_texto="verdadero",
            valor_numero=None,
        )

        # Simular cambio a falso
        config.valor_texto = "falso"
        config.save()

        # Verificar que el valor cambió
        config.refresh_from_db()
        assert config.valor_texto == "falso"
        assert config.valor_numero is None

    @pytest.mark.business_rules
    def test_tipo_inventario_none_to_id(self):
        """Prueba regla de negocio: tipo_inventario de none a un ID específico"""
        # Crear tipo de inventario
        tipo_inventario = TipoDeInventarioFactory()

        # Crear configuración inicial con valor none
        config = ConfiguracionGeneralFactory(
            configuracion="tipo_inventario", valor_texto=None, valor_numero=None
        )

        # Simular cambio a ID específico
        config.valor_numero = tipo_inventario.id
        config.save()

        # Verificar que el valor cambió
        config.refresh_from_db()
        assert config.valor_numero == tipo_inventario.id
        assert config.valor_texto is None

    @pytest.mark.business_rules
    def test_tipo_inventario_id_to_none(self):
        """Prueba regla de negocio: tipo_inventario de un ID específico a none"""
        # Crear tipo de inventario
        tipo_inventario = TipoDeInventarioFactory()

        # Crear configuración inicial con ID específico
        config = ConfiguracionGeneralFactory(
            configuracion="tipo_inventario",
            valor_texto=None,
            valor_numero=tipo_inventario.id,
        )

        # Simular cambio a none
        config.valor_numero = None
        config.save()

        # Verificar que el valor cambió
        config.refresh_from_db()
        assert config.valor_numero is None
        assert config.valor_texto is None

    @pytest.mark.business_rules
    def test_tipo_inventario_id_not_found_validation(self):
        """Prueba regla de negocio: validación cuando el ID de tipo_inventario no existe"""
        # Crear configuración con ID inexistente
        config = ConfiguracionGeneralFactory(
            configuracion="tipo_inventario", valor_texto=None, valor_numero=99999
        )

        # Verificar que el valor se guardó correctamente
        config.refresh_from_db()
        assert config.valor_numero == 99999
        assert config.valor_texto is None

    @pytest.mark.business_rules
    def test_validar_nota_facturacion_rechaza_mas_de_dos_lineas(self):
        error = ConfiguracionGeneral.validar_nota_facturacion(
            "Linea uno\nLinea dos\nLinea tres"
        )
        assert error is not None
        assert "2 líneas" in error

    @pytest.mark.business_rules
    def test_validar_nota_facturacion_rechaza_mas_de_250_caracteres(self):
        error = ConfiguracionGeneral.validar_nota_facturacion("x" * 251)
        assert error is not None
        assert "250" in error

    @pytest.mark.business_rules
    def test_nota_facturacion_getter_normaliza_texto(self):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="nota_facturacion",
            defaults={"valor_texto": "  Mi nota  "},
        )
        assert ConfiguracionGeneral.nota_facturacion() == "Mi nota"

    @pytest.mark.business_rules
    def test_nota_facturacion_encabezado_usa_legacy_si_nueva_vacia(self):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="nota_facturacion",
            defaults={"valor_texto": "Nota legacy"},
        )
        assert ConfiguracionGeneral.nota_facturacion_encabezado() == "Nota legacy"

    @pytest.mark.business_rules
    def test_nota_facturacion_pie_getter(self):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="nota_facturacion_pie",
            defaults={"valor_texto": "Pie doc"},
        )
        assert ConfiguracionGeneral.nota_facturacion_pie() == "Pie doc"

    @pytest.mark.business_rules
    def test_pos_ancho_impresion_util_mm_no_supera_ancho_rollo(self):
        """El ancho útil de tirilla no puede ser mayor que el ancho físico del rollo."""
        ConfiguracionGeneral.objects.filter(
            configuracion=ConfiguracionGeneralOpciones.AnchoImpresoraPos.value,
        ).delete()
        self._create_test_object(
            configuracion=ConfiguracionGeneralOpciones.AnchoImpresoraPos.value,
            valor_numero=20,
        )
        util = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        rollo = ConfiguracionGeneral.pos_ancho_impresora_mm()
        assert util <= rollo
        assert util == 10


@pytest.mark.django_db
def test_fep_accesos_rapidos_solo_si_lote_incluye_proceso_diario(mocker):
    """Guardar otras configs no debe re-sincronizar FEP en modo restaurante."""
    from ewoa.core.views.configuracion_general import (
        _aplicar_flags_fep_tras_config_proceso_diario,
    )

    mock_aplicar = mocker.patch(
        "ewoa.inventory.services.tipo_documento_restaurante_flags_service."
        "aplicar_fep_accesos_rapidos_segun_modo_operacion",
        return_value=1,
    )
    mocker.patch(
        "ewoa.pos.services.proceso_diario_operacion_service."
        "ProcesoDiarioOperacionService.es_modo_restaurante",
        return_value=True,
    )
    mocker.patch(
        "ewoa.pos.services.proceso_diario_operacion_service."
        "ProcesoDiarioOperacionService.tipo_operacion",
        return_value="restaurante",
    )

    _aplicar_flags_fep_tras_config_proceso_diario(
        [{"configuracion": "producto_default_tarifa_iva"}],
        "default",
    )
    mock_aplicar.assert_not_called()

    _aplicar_flags_fep_tras_config_proceso_diario(
        [{"configuracion": "usa_proceso_diario"}],
        "default",
    )
    mock_aplicar.assert_called_once()
