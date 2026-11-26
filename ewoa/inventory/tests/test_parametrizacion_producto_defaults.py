"""Defaults de parametrización al crear productos y en datos predeterminados."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.tests.factories import UnidadDeMedidaFactory
from ewoa.inventory.errors.errores_datos_predeterminados import (
    DatosPredeterminadosValidationError,
)
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.serializers.productos import ProductoSerializer
from ewoa.inventory.services.datos_predeterminados_services import (
    DatosPredeterminadosService,
)
from ewoa.inventory.services.producto_services import ProductoService
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices
from ewoa.inventory.services.tipo_inventario_default_resolver import (
    resolver_tipo_inventario_id_por_clasificacion,
)
from ewoa.inventory.tests.factories import DianTarifaIncFactory, DianTarifaIvaFactory

User = get_user_model()
pytestmark = pytest.mark.django_db


def _usuario_crear():
    user = User.objects.create_user(
        username="param_prod_defaults",
        email="param_prod@test.com",
        password="testpass123",
    )
    perms = Permission.objects.filter(
        codename__in=["add_producto", "view_producto", "change_producto"],
        content_type__app_label="inventory",
    )
    user.user_permissions.set(perms)
    return user


def _unidad_default() -> UnidadDeMedida:
    return UnidadDeMedida.objects.filter(descripcion__iexact="Unidad").first() or (
        UnidadDeMedidaFactory(codigo="UND-P", descripcion="Unidad")
    )


class TestProductoDefaultsHelpers:
    def test_asignar_tarifa_iva_por_defecto_si_vacia(self):
        iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_iva",
            defaults={"valor_numero": iva.id},
        )
        data: dict = {}
        ProductoService._asignar_tarifa_iva_por_defecto_si_vacia(data)
        assert data["tarifa_iva"] == iva.id

    def test_asignar_tarifa_iva_no_sobrescribe_valor_enviado(self):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_iva",
            defaults={"valor_numero": 999},
        )
        data = {"tarifa_iva": 123}
        ProductoService._asignar_tarifa_iva_por_defecto_si_vacia(data)
        assert data["tarifa_iva"] == 123

    def test_asignar_tarifa_inc_por_defecto_si_vacia(self):
        inc = DianTarifaIncFactory(porcentaje=Decimal("8"))
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_inc",
            defaults={"valor_numero": inc.id},
        )
        data: dict = {}
        ProductoService._asignar_tarifa_inc_por_defecto_si_vacia(data)
        assert data["tarifa_inc"] == inc.id

    def test_asignar_maneja_existencias_por_defecto_si_vacia(self):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_maneja_existencias",
            defaults={"valor_booleano": True},
        )
        data: dict = {}
        ProductoService._asignar_maneja_existencias_por_defecto_si_vacia(data)
        assert data["maneja_existencias"] is True

    def test_asignar_maneja_existencias_false_por_defecto(self):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_maneja_existencias",
            defaults={"valor_booleano": False},
        )
        data: dict = {}
        ProductoService._asignar_maneja_existencias_por_defecto_si_vacia(data)
        assert data["maneja_existencias"] is False

    def test_asignar_maneja_existencias_respeta_valor_explicito(self):
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_maneja_existencias",
            defaults={"valor_booleano": True},
        )
        data = {"maneja_existencias": False}
        ProductoService._asignar_maneja_existencias_por_defecto_si_vacia(data)
        assert data["maneja_existencias"] is False

    def test_asignar_tipo_inventario_por_defecto_si_vacia(self, monkeypatch):
        tipo = TipoDeInventarioFactory(
            descripcion="Mercancía",
            tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tipo_inventario",
            defaults={"valor_numero": tipo.id},
        )
        monkeypatch.setattr(
            "ewoa.inventory.services.producto_services."
            "empresa_tiene_modulo_contabilidad_para_usuario",
            lambda _user: True,
        )
        data: dict = {}
        ProductoService._asignar_tipo_inventario_por_defecto_si_vacia(data, None)
        assert data["tipo_inventario"] == tipo.id

    def test_resolver_tipo_inventario_id_mercancia(self):
        tipo = TipoDeInventarioFactory(
            descripcion="Mercancía",
            tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
        )
        assert (
            resolver_tipo_inventario_id_por_clasificacion(
                int(TipoInventarioClasificacionChoices.MERCANCIA)
            )
            == tipo.id
        )


class TestCreateProductoConDefaultsParametrizacion:
    def test_create_producto_aplica_defaults_configuracion(self):
        user = _usuario_crear()
        _unidad_default()
        iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        inc = DianTarifaIncFactory(porcentaje=Decimal("4"))
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_iva",
            defaults={"valor_numero": iva.id},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_inc",
            defaults={"valor_numero": inc.id},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_maneja_existencias",
            defaults={"valor_booleano": True},
        )

        data = {
            "codigo": "P-PARAM-1",
            "descripcion": "Producto con defaults parametrización",
            "activo": True,
            "usar_en_facturacion": True,
            "tarifa_iva": iva.id,
        }
        serializer = ProductoSerializer(data=data)
        result = ProductoService.create_producto(user, serializer)
        producto = Producto.objects.get(pk=result["data"]["id"])
        assert producto.maneja_existencias is True
        assert producto.tarifa_inc_id == inc.id


class TestDatosPredeterminadosParametrizacion:
    def test_get_incluye_producto_default_maneja_existencias(self):
        user = _usuario_crear()
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_maneja_existencias",
            defaults={"valor_booleano": True},
        )
        result = DatosPredeterminadosService.get_datos_predeterminados(user)
        data = result["data"]
        assert data["maneja_existencias"] is True
        assert data["producto_default_maneja_existencias"] is True

    def test_get_tarifas_default_en_datos_predeterminados(self):
        user = _usuario_crear()
        iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        inc = DianTarifaIncFactory(porcentaje=Decimal("8"))
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_iva",
            defaults={"valor_numero": iva.id},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_inc",
            defaults={"valor_numero": inc.id},
        )
        result = DatosPredeterminadosService.get_datos_predeterminados(user)
        data = result["data"]
        assert data["tarifa_iva_default_id"] == iva.id
        assert data["tarifa_inc_default_id"] == inc.id


class TestActualizarDatosPredeterminados:
    def _payload_base(self) -> dict:
        return {"maneja_existencias": True, "usar_en_facturacion": True}

    def test_update_guarda_maneja_existencias_en_clave_de_parametrizacion(self):
        user = _usuario_crear()
        DatosPredeterminadosService.update_datos_predeterminados(
            user, {**self._payload_base(), "maneja_existencias": False}
        )
        assert ConfiguracionGeneral.producto_default_maneja_existencias() is False

    def test_update_guarda_tarifas_por_defecto(self):
        user = _usuario_crear()
        iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        inc = DianTarifaIncFactory(porcentaje=Decimal("8"))

        result = DatosPredeterminadosService.update_datos_predeterminados(
            user,
            {
                **self._payload_base(),
                "tarifa_iva_default_id": iva.id,
                "tarifa_inc_default_id": inc.id,
            },
        )

        assert ConfiguracionGeneral.producto_default_tarifa_iva_id() == iva.id
        assert ConfiguracionGeneral.producto_default_tarifa_inc_id() == inc.id
        assert result["data"]["tarifa_iva_default_id"] == iva.id
        assert result["data"]["tarifa_inc_default_id"] == inc.id

    def test_update_con_tarifa_nula_limpia_la_configuracion(self):
        user = _usuario_crear()
        iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_iva",
            defaults={"valor_numero": iva.id},
        )

        DatosPredeterminadosService.update_datos_predeterminados(
            user, {**self._payload_base(), "tarifa_iva_default_id": None}
        )

        assert ConfiguracionGeneral.producto_default_tarifa_iva_id() is None

    def test_update_sin_la_clave_no_toca_la_tarifa_existente(self):
        user = _usuario_crear()
        iva = DianTarifaIvaFactory(porcentaje=Decimal("19"))
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="producto_default_tarifa_iva",
            defaults={"valor_numero": iva.id},
        )

        DatosPredeterminadosService.update_datos_predeterminados(
            user, self._payload_base()
        )

        assert ConfiguracionGeneral.producto_default_tarifa_iva_id() == iva.id

    def test_update_rechaza_tarifa_inexistente(self):
        user = _usuario_crear()
        with pytest.raises(DatosPredeterminadosValidationError):
            DatosPredeterminadosService.update_datos_predeterminados(
                user, {**self._payload_base(), "tarifa_inc_default_id": 999999}
            )
