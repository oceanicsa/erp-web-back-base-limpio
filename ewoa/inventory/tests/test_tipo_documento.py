"""
Pruebas unitarias para el modelo TipoDocumento.
"""

import pytest
from django.core.exceptions import ValidationError

from ewoa.common.mixins_tests import (
    CodigoFieldMixin,
    DescripcionFieldMixin,
    ModelTestMixin,
    TimestampsMixin,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
    ModoInterfazCxcChoices,
    NaturalezaChoices,
    TipoDocumento,
)
from ewoa.inventory.tests.factories import TipoDocumentoFactory


@pytest.mark.django_db
class TestTipoDocumento(
    ModelTestMixin,
    CodigoFieldMixin,
    DescripcionFieldMixin,
    TimestampsMixin,
):
    """Pruebas para el modelo TipoDocumento."""

    # Configuración para ModelTestMixin
    model_class = TipoDocumento
    expected_verbose_name = "tipo de documento"
    expected_verbose_name_plural = "tipos de documentos"
    expected_ordering = ["codigo", "descripcion"]

    def _create_test_object(self, **kwargs):
        """Método helper para crear objetos de prueba usando el factory."""
        return TipoDocumentoFactory(**kwargs)

    # ===== SOBRESCRIBIR MÉTODOS DE MIXINS =====

    @pytest.mark.method
    def test_descripcion_str_representation(self):
        """Sobrescribir: TipoDocumento tiene formato personalizado."""
        obj = self._create_test_object(
            codigo="TD001", descripcion="Test Descripción", naturaleza="E"
        )
        expected_str = "TD001 - Test Descripción  (Entrada)"
        assert str(obj) == expected_str

    @pytest.mark.method
    def test_descripcion_display_name(self):
        """Sobrescribir: TipoDocumento tiene formato personalizado."""
        obj = self._create_test_object(
            codigo="TD001", descripcion="Test Descripción", naturaleza="E"
        )
        expected_display = "TD001 - Test Descripción  (Entrada)"
        assert obj.display_name == expected_display

    @pytest.mark.method
    def test_codigo_str_representation(self):
        """Sobrescribir: TipoDocumento tiene formato personalizado."""
        obj = self._create_test_object(
            codigo="TEST001", descripcion="Test", naturaleza="S"
        )
        expected_str = "TEST001 - Test  (Salida)"
        assert str(obj) == expected_str

    # ===== PRUEBAS ESPECÍFICAS DEL MODELO =====

    # Pruebas para el campo naturaleza
    @pytest.mark.field
    def test_naturaleza_required(self):
        """Prueba que naturaleza es requerido."""
        with pytest.raises(ValidationError):
            tipo = TipoDocumento(codigo="TD001", descripcion="Test")
            tipo.full_clean()

    @pytest.mark.field
    def test_naturaleza_valid_choices(self):
        """Prueba que naturaleza acepta valores válidos."""
        for choice in NaturalezaChoices:
            tipo = TipoDocumentoFactory(naturaleza=choice.value)
            assert tipo.naturaleza == choice.value

    @pytest.mark.field
    def test_naturaleza_invalid_choice(self):
        """Prueba que naturaleza rechaza valores inválidos."""
        with pytest.raises(ValidationError):
            tipo = TipoDocumento(codigo="TD001", descripcion="Test", naturaleza="X")
            tipo.full_clean()

    @pytest.mark.field
    def test_naturaleza_max_length(self):
        """Prueba que naturaleza respeta max_length."""
        max_length = TipoDocumento._meta.get_field("naturaleza").max_length
        assert max_length == 1

    # Pruebas para clase_documento
    @pytest.mark.field
    def test_clase_documento_default_value(self):
        """Prueba que clase_documento tiene default 10."""
        tipo = TipoDocumento(codigo="TD001", descripcion="Test", naturaleza="E")
        assert tipo.clase_documento == 10

    @pytest.mark.field
    def test_modo_interfaz_cxc_default(self):
        """CxC: sin interfaz por defecto."""
        tipo = TipoDocumento(codigo="TD001", descripcion="Test", naturaleza="E")
        assert tipo.modo_interfaz_cxc == ModoInterfazCxcChoices.SIN_INTERFAZ

    @pytest.mark.field
    def test_modo_interfaz_cxc_choices(self):
        """CxC: acepta 0 y 1 según enumeración."""
        for choice in ModoInterfazCxcChoices:
            tipo = TipoDocumentoFactory(modo_interfaz_cxc=choice.value)
            assert tipo.modo_interfaz_cxc == choice.value

    @pytest.mark.field
    def test_clase_documento_can_be_changed(self):
        """Prueba que clase_documento puede ser cambiado."""
        tipo = TipoDocumentoFactory(clase_documento=20)
        assert tipo.clase_documento == 20

    @pytest.mark.field
    def test_clase_documento_required(self):
        """Prueba que clase_documento es requerido."""
        # Crear usando factory que tiene todos los campos requeridos
        tipo = self._create_test_object(
            codigo="TD001", descripcion="Test", naturaleza="E"
        )
        tipo.full_clean()  # No debe lanzar excepción
        assert tipo.clase_documento == 10  # Default value

    # Pruebas para campos BooleanField
    @pytest.mark.field
    def test_afecta_inventario_default_true(self):
        """Prueba que afecta_inventario tiene default True."""
        tipo = TipoDocumento(codigo="TD001", descripcion="Test", naturaleza="E")
        assert tipo.afecta_inventario is True

    @pytest.mark.field
    def test_afecta_inventario_can_be_false(self):
        """Prueba que afecta_inventario puede ser False."""
        tipo = TipoDocumentoFactory(afecta_inventario=False)
        assert tipo.afecta_inventario is False

    @pytest.mark.field
    def test_requiere_cantidad_default_true(self):
        """Prueba que requiere_cantidad tiene default True."""
        tipo = TipoDocumento(codigo="TD001", descripcion="Test", naturaleza="E")
        assert tipo.requiere_cantidad is True

    @pytest.mark.field
    def test_requiere_cantidad_can_be_false(self):
        """Prueba que requiere_cantidad puede ser False."""
        tipo = TipoDocumentoFactory(requiere_cantidad=False)
        assert tipo.requiere_cantidad is False

    @pytest.mark.field
    def test_toma_costo_promedio_default_true(self):
        """Prueba que toma_costo_promedio tiene default True."""
        tipo = TipoDocumento(codigo="TD001", descripcion="Test", naturaleza="E")
        assert tipo.toma_costo_promedio is True

    @pytest.mark.field
    def test_toma_costo_promedio_can_be_false(self):
        """Prueba que toma_costo_promedio puede ser False."""
        tipo = TipoDocumentoFactory(toma_costo_promedio=False)
        assert tipo.toma_costo_promedio is False

    @pytest.mark.field
    def test_control_precio_venta_default_false(self):
        """Prueba que control_precio_venta tiene default False."""
        tipo = TipoDocumento(codigo="TD001", descripcion="Test", naturaleza="E")
        assert tipo.control_precio_venta is False

    @pytest.mark.field
    def test_control_precio_venta_can_be_true(self):
        """Prueba que control_precio_venta puede ser True."""
        tipo = TipoDocumentoFactory(control_precio_venta=True)
        assert tipo.control_precio_venta is True

    # Pruebas para campos de cabecera con choices
    @pytest.mark.field
    def test_cab_req_forma_pago_valid_choices(self):
        """Prueba que cab_req_forma_pago acepta valores válidos."""
        for choice in CabReqFormaPagoChoices:
            tipo = TipoDocumentoFactory(cab_req_forma_pago=choice.value)
            assert tipo.cab_req_forma_pago == choice.value

    @pytest.mark.field
    def test_cab_req_forma_pago_invalid_choice(self):
        """Prueba que cab_req_forma_pago rechaza valores inválidos."""
        with pytest.raises(ValidationError):
            tipo = TipoDocumento(
                codigo="TD001",
                descripcion="Test",
                naturaleza="E",
                cab_req_forma_pago=99,
            )
            tipo.full_clean()

    @pytest.mark.field
    def test_cab_req_tercero_valid_choices(self):
        """Prueba que cab_req_tercero acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_tercero=choice.value)
            assert tipo.cab_req_tercero == choice.value

    @pytest.mark.field
    def test_cab_req_dir_despacho_valid_choices(self):
        """Prueba que cab_req_dir_despacho acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_dir_despacho=choice.value)
            assert tipo.cab_req_dir_despacho == choice.value

    @pytest.mark.field
    def test_cab_req_patron_contable_valid_choices(self):
        """Prueba que cab_req_patron_contable acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_patron_contable=choice.value)
            assert tipo.cab_req_patron_contable == choice.value

    @pytest.mark.field
    def test_cab_req_documento_externo_valid_choices(self):
        """Prueba que cab_req_documento_externo acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_documento_externo=choice.value)
            assert tipo.cab_req_documento_externo == choice.value

    @pytest.mark.field
    def test_cab_req_vendedor_valid_choices(self):
        """Prueba que cab_req_vendedor acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_vendedor=choice.value)
            assert tipo.cab_req_vendedor == choice.value

    @pytest.mark.field
    def test_cab_req_inc_bolsa_valid_choices(self):
        """Prueba que cab_req_inc_bolsa acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_inc_bolsa=choice.value)
            assert tipo.cab_req_inc_bolsa == choice.value

    @pytest.mark.field
    def test_cab_req_propina_valid_choices_y_default_no(self):
        """cab_req_propina acepta 0/1/2 y por defecto es No (apagado)."""
        tipo_default = TipoDocumentoFactory()
        assert tipo_default.cab_req_propina == CabReqTipoDocumentoChoices.NO
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_propina=choice.value)
            assert tipo.cab_req_propina == choice.value

    @pytest.mark.field
    def test_cab_req_flete_valid_choices(self):
        """Prueba que cab_req_flete acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_flete=choice.value)
            assert tipo.cab_req_flete == choice.value

    @pytest.mark.field
    def test_cab_req_orden_de_compra_valid_choices(self):
        """Prueba que cab_req_orden_de_compra acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_orden_de_compra=choice.value)
            assert tipo.cab_req_orden_de_compra == choice.value

    @pytest.mark.field
    def test_cab_req_contrato_valid_choices(self):
        """Prueba que cab_req_contrato acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_contrato=choice.value)
            assert tipo.cab_req_contrato == choice.value

    @pytest.mark.field
    def test_cab_req_observacion_valid_choices(self):
        """Prueba que cab_req_observacion acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(cab_req_observacion=choice.value)
            assert tipo.cab_req_observacion == choice.value

    # Pruebas para campos de detalle con choices
    @pytest.mark.field
    def test_det_req_tarifa_iva_valid_choices(self):
        """Prueba que det_req_tarifa_iva acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_tarifa_iva=choice.value)
            assert tipo.det_req_tarifa_iva == choice.value

    @pytest.mark.field
    def test_det_req_tarifa_impoconsumo_valid_choices(self):
        """Prueba que det_req_tarifa_impoconsumo acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_tarifa_impoconsumo=choice.value)
            assert tipo.det_req_tarifa_impoconsumo == choice.value

    @pytest.mark.field
    def test_det_req_descuento_porcentaje_valid_choices(self):
        """Prueba que det_req_descuento_porcentaje acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_descuento_porcentaje=choice.value)
            assert tipo.det_req_descuento_porcentaje == choice.value

    @pytest.mark.field
    def test_det_req_descuento_dinero_valid_choices(self):
        """Prueba que det_req_descuento_dinero acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_descuento_dinero=choice.value)
            assert tipo.det_req_descuento_dinero == choice.value

    @pytest.mark.field
    def test_det_req_vendedor_valid_choices(self):
        """Prueba que det_req_vendedor acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_vendedor=choice.value)
            assert tipo.det_req_vendedor == choice.value

    @pytest.mark.field
    def test_det_req_centro_de_costo_valid_choices(self):
        """Prueba que det_req_centro_de_costo acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_centro_de_costo=choice.value)
            assert tipo.det_req_centro_de_costo == choice.value

    @pytest.mark.field
    def test_det_req_tercero01_valid_choices(self):
        """Prueba que det_req_tercero01 acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_tercero01=choice.value)
            assert tipo.det_req_tercero01 == choice.value

    @pytest.mark.field
    def test_det_req_observacion_valid_choices(self):
        """Prueba que det_req_observacion acepta valores válidos."""
        for choice in CabReqTipoDocumentoChoices:
            tipo = TipoDocumentoFactory(det_req_observacion=choice.value)
            assert tipo.det_req_observacion == choice.value

    # ===== PRUEBAS DE REPRESENTACIONES =====

    @pytest.mark.method
    def test_str_representation(self):
        """Prueba la representación string del modelo."""
        tipo = TipoDocumentoFactory(
            codigo="TD001", descripcion="Factura de Venta", naturaleza="S"
        )
        expected_str = "TD001 - Factura de Venta  (Salida)"
        assert str(tipo) == expected_str

    @pytest.mark.method
    def test_repr_representation(self):
        """Prueba la representación repr del modelo."""
        tipo = TipoDocumentoFactory(codigo="TD001", descripcion="Factura de Venta")
        expected_repr = (
            f"TipoDocumento(id={tipo.id}, codigo=TD001, descripcion=Factura de Venta)"
        )
        assert repr(tipo) == expected_repr

    @pytest.mark.method
    def test_display_name_property(self):
        """Prueba la propiedad display_name."""
        tipo = TipoDocumentoFactory(
            codigo="TD001", descripcion="Factura de Venta", naturaleza="S"
        )
        expected_display = "TD001 - Factura de Venta  (Salida)"
        assert tipo.display_name == expected_display

    # ===== PRUEBAS DE MÉTODOS ABSTRACTOS =====

    # ===== PRUEBAS DE METADATOS =====

    @pytest.mark.meta
    def test_meta_app_label(self):
        """Prueba que el app_label está configurado correctamente."""
        assert TipoDocumento._meta.app_label == "inventory"

    @pytest.mark.meta
    def test_meta_db_table(self):
        """Prueba que la tabla de base de datos está configurada correctamente."""
        assert TipoDocumento._meta.db_table == "inp_tipo_documento"

    @pytest.mark.meta
    def test_meta_verbose_names(self):
        """Prueba que los verbose names están configurados correctamente."""
        assert TipoDocumento._meta.verbose_name == "tipo de documento"
        assert TipoDocumento._meta.verbose_name_plural == "tipos de documentos"

    @pytest.mark.meta
    def test_meta_indexes(self):
        """Prueba que los índices están configurados correctamente."""
        indexes = TipoDocumento._meta.indexes
        assert len(indexes) == 1

        # Verificar índice de codigo
        codigo_index = indexes[0]
        assert codigo_index.fields == ["codigo"]

    # ===== PRUEBAS DE CHOICES =====

    @pytest.mark.choices
    def test_naturaleza_choices_values(self):
        """Prueba que las choices de naturaleza tienen los valores correctos."""
        choices = dict(NaturalezaChoices.choices)
        assert choices["E"] == "Entrada"
        assert choices["T"] == "Traslado"
        assert choices["S"] == "Salida"

    @pytest.mark.choices
    def test_cab_req_forma_pago_choices_values(self):
        """Prueba que las choices de cab_req_forma_pago tienen los valores correctos."""
        choices = dict(CabReqFormaPagoChoices.choices)
        assert choices[0] == "No"
        assert choices[1] == "Si único"
        assert choices[2] == "Si múltiple"

    @pytest.mark.choices
    def test_cab_req_tipo_documento_choices_values(self):
        """Prueba que las choices de CabReqTipoDocumentoChoices tienen los valores correctos."""
        choices = dict(CabReqTipoDocumentoChoices.choices)
        assert choices[0] == "No"
        assert choices[1] == "Si requerido"
        assert choices[2] == "Si opcional"

    # ===== PRUEBAS DE VALIDACIÓN INTEGRAL =====

    @pytest.mark.integration
    def test_create_tipo_documento_entrada_complete(self):
        """Prueba crear un tipo de documento de entrada completo."""
        tipo = TipoDocumentoFactory(
            codigo="ENT001",
            descripcion="Entrada por Compra",
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )

        assert tipo.codigo == "ENT001"
        assert tipo.descripcion == "Entrada por Compra"
        assert tipo.naturaleza == "E"
        assert tipo.afecta_inventario is True
        assert tipo.requiere_cantidad is True
        assert tipo.cab_req_tercero == 1
        assert tipo.cab_req_forma_pago == 1

    @pytest.mark.integration
    def test_create_tipo_documento_salida_complete(self):
        """Prueba crear un tipo de documento de salida completo."""
        tipo = TipoDocumentoFactory(
            codigo="SAL001",
            descripcion="Factura de Venta",
            naturaleza=NaturalezaChoices.SALIDA,
            afecta_inventario=True,
            control_precio_venta=True,
            cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
            det_req_tarifa_iva=CabReqTipoDocumentoChoices.SI_REQUERIDO,
        )

        assert tipo.codigo == "SAL001"
        assert tipo.descripcion == "Factura de Venta"
        assert tipo.naturaleza == "S"
        assert tipo.afecta_inventario is True
        assert tipo.control_precio_venta is True
        assert tipo.cab_req_tercero == 1
        assert tipo.det_req_tarifa_iva == 1

    @pytest.mark.integration
    def test_create_tipo_documento_traslado_complete(self):
        """Prueba crear un tipo de documento de traslado completo."""
        tipo = TipoDocumentoFactory(
            codigo="TRA001",
            descripcion="Traslado entre Bodegas",
            naturaleza=NaturalezaChoices.TRASLADO,
            afecta_inventario=True,
            cab_req_tercero=CabReqTipoDocumentoChoices.NO,
            cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        )

        assert tipo.codigo == "TRA001"
        assert tipo.descripcion == "Traslado entre Bodegas"
        assert tipo.naturaleza == "T"
        assert tipo.afecta_inventario is True
        assert tipo.cab_req_tercero == 0
        assert tipo.cab_req_forma_pago == 0


# ===== FIXTURES ADICIONALES =====


@pytest.fixture
def tipo_documento():
    """Fixture para crear un tipo de documento de prueba."""
    return TipoDocumentoFactory()


@pytest.fixture
def multiple_tipos_documento():
    """Fixture para crear múltiples tipos de documento."""
    return TipoDocumentoFactory.create_batch(5)


@pytest.fixture
def tipo_documento_entrada():
    """Fixture para crear tipo de documento de entrada."""
    return TipoDocumentoFactory(
        codigo="ENT001",
        descripcion="Entrada por Compra",
        naturaleza=NaturalezaChoices.ENTRADA,
        afecta_inventario=True,
        requiere_cantidad=True,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
    )


@pytest.fixture
def tipo_documento_salida():
    """Fixture para crear tipo de documento de salida."""
    return TipoDocumentoFactory(
        codigo="SAL001",
        descripcion="Factura de Venta",
        naturaleza=NaturalezaChoices.SALIDA,
        afecta_inventario=True,
        control_precio_venta=True,
        cab_req_tercero=CabReqTipoDocumentoChoices.SI_REQUERIDO,
    )


@pytest.fixture
def tipo_documento_traslado():
    """Fixture para crear tipo de documento de traslado."""
    return TipoDocumentoFactory(
        codigo="TRA001",
        descripcion="Traslado entre Bodegas",
        naturaleza=NaturalezaChoices.TRASLADO,
        afecta_inventario=True,
        cab_req_tercero=CabReqTipoDocumentoChoices.NO,
    )


@pytest.fixture
def tipo_documento_no_afecta_inventario():
    """Fixture para crear tipo de documento que no afecta inventario."""
    return TipoDocumentoFactory(
        codigo="SER001",
        descripcion="Factura de Servicios",
        naturaleza=NaturalezaChoices.SALIDA,
        afecta_inventario=False,
        requiere_cantidad=False,
    )
