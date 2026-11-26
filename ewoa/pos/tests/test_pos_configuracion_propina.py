"""
Pruebas: propina POS / Facturación en GET /api/pos/configuracion/.

Cubre el bug histórico ``get_int(...) or 10`` (0% se forzaba a 10%) y la
clave independiente ``factura_propina_porcentaje``.
"""

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory, force_authenticate

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.pos.views.configuracion import PosConfiguracionView
from ewoa.users.tests.factories import UserFactory


def _user_con_permiso_config():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="view_configuraciongeneral",
        content_type__app_label="core",
    )
    user.user_permissions.add(perm)
    return user


def _get_configuracion(user):
    factory = APIRequestFactory()
    request = factory.get("/api/pos/configuracion/")
    force_authenticate(request, user=user)
    return PosConfiguracionView.as_view()(request)


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.api
class TestPosConfiguracionPropina:
    def test_pos_propina_cero_no_se_fuerza_a_diez(self):
        ConfiguracionGeneralFactory(
            configuracion="pos_propina_porcentaje",
            valor_numero=0,
            valor_texto=None,
        )
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        assert response.data["data"]["propina_porcentaje"] == 0

    def test_pos_propina_ausente_usa_default_diez(self):
        ConfiguracionGeneral.objects.filter(
            configuracion="pos_propina_porcentaje"
        ).delete()
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        assert response.data["data"]["propina_porcentaje"] == 10

    def test_factura_propina_default_cero_si_ausente(self):
        ConfiguracionGeneral.objects.filter(
            configuracion="factura_propina_porcentaje"
        ).delete()
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        assert response.data["data"]["factura_propina_porcentaje"] == 0

    def test_factura_propina_respeta_valor_configurado(self):
        ConfiguracionGeneralFactory(
            configuracion="factura_propina_porcentaje",
            valor_numero=15,
            valor_texto=None,
        )
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        assert response.data["data"]["factura_propina_porcentaje"] == 15

    def test_pos_y_factura_propina_son_independientes(self):
        ConfiguracionGeneralFactory(
            configuracion="pos_propina_porcentaje",
            valor_numero=10,
            valor_texto=None,
        )
        ConfiguracionGeneralFactory(
            configuracion="factura_propina_porcentaje",
            valor_numero=0,
            valor_texto=None,
        )
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        data = response.data["data"]
        assert data["propina_porcentaje"] == 10
        assert data["factura_propina_porcentaje"] == 0

    def test_incluye_flags_proceso_diario(self):
        ConfiguracionGeneralFactory(
            configuracion="usa_proceso_diario",
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion="proceso_diario_tipo_operacion",
            valor_texto="restaurante",
        )
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        data = response.data["data"]
        assert data["usa_proceso_diario"] is True
        assert data["tipo_operacion"] == "restaurante"

    def test_teclado_numerico_defaults_sin_configuracion(self):
        ConfiguracionGeneral.objects.filter(
            configuracion__in=(
                "pos_pago_teclado_numerico",
                "factura_pago_teclado_numerico",
            )
        ).delete()
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        data = response.data["data"]
        assert data["pos_pago_teclado_numerico"] is True
        assert data["factura_pago_teclado_numerico"] is False

    def test_teclado_numerico_respeta_valores_configurados(self):
        ConfiguracionGeneralFactory(
            configuracion="pos_pago_teclado_numerico",
            valor_booleano=False,
        )
        ConfiguracionGeneralFactory(
            configuracion="factura_pago_teclado_numerico",
            valor_booleano=True,
        )
        response = _get_configuracion(_user_con_permiso_config())
        assert response.status_code == 200
        data = response.data["data"]
        assert data["pos_pago_teclado_numerico"] is False
        assert data["factura_pago_teclado_numerico"] is True


@pytest.mark.django_db
@pytest.mark.unit
class TestConfiguracionGeneralGetIntPropinaCero:
    def test_get_int_devuelve_cero_no_none(self):
        ConfiguracionGeneralFactory(
            configuracion="pos_propina_porcentaje",
            valor_numero=0,
            valor_texto=None,
        )
        assert ConfiguracionGeneral.get_int("pos_propina_porcentaje", default=10) == 0
