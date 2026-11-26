"""
Tests — facturación masiva (configuración y preview).
"""

# pylint: disable=redefined-outer-name

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.facturacion_masiva_keys import (
    CONFIG_USAR_FACTURACION_MASIVA,
)
from ewoa.inventory.errors.errores_facturacion_masiva import (
    FacturacionMasivaModuloInactivoError,
)
from ewoa.inventory.models.facturacion_masiva import FacturacionMasivaTerceroConfig
from ewoa.inventory.services.facturacion_masiva_config_service import (
    FacturacionMasivaConfigService,
)
from ewoa.inventory.services.facturacion_masiva_ejecucion_service import (
    FacturacionMasivaEjecucionService,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def usuario_con_permisos_masiva(user):
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(FacturacionMasivaTerceroConfig)
    for codename in ("gestionar_facturacion_masiva", "generar_facturacion_masiva"):
        perm = Permission.objects.get(content_type=ct, codename=codename)
        user.user_permissions.add(perm)
    return user


def test_modulo_inactivo_bloquea_parametros(usuario_con_permisos_masiva):
    ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_USAR_FACTURACION_MASIVA
    ).delete()
    with pytest.raises(FacturacionMasivaModuloInactivoError):
        FacturacionMasivaConfigService.obtener_parametros(usuario_con_permisos_masiva)


def test_preview_sin_terceros(usuario_con_permisos_masiva):
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_USAR_FACTURACION_MASIVA,
        defaults={"valor_booleano": True},
    )
    from datetime import date

    from ewoa.common.models.periodo import EstadoPeriodoChoices
    from ewoa.common.tests.factories import PeriodoFactory

    PeriodoFactory(anio=2026, mes=11, estado=EstadoPeriodoChoices.ABIERTO)
    data = FacturacionMasivaEjecucionService.preview(
        usuario_con_permisos_masiva,
        {"fecha_factura": date(2026, 11, 1)},
    )
    assert data["terceros"] == 0


def test_error_modulo_inactivo_en_ingles():
    from django.utils import translation

    with translation.override("en"):
        err = FacturacionMasivaModuloInactivoError()
    assert "Mass billing is not enabled" in err.detail["message"]
