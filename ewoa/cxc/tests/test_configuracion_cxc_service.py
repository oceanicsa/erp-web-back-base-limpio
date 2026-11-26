"""Pruebas del servicio de configuración CxC (ajuste al peso)."""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.services.configuracion_cxc_service import (
    CONFIG_KEY_AJUSTE_PESO,
    ConfiguracionCxcService,
)
from ewoa.users.tests.factories import UserFactory


def _grant_perm(user, codename, model):
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxc",
        content_type__model=model,
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_obtener_ajuste_sin_registro_previo_devuelve_cero():
    """Sin fila en configuración general, el tope de ajuste al peso se interpreta como 0."""
    user = UserFactory()
    _grant_perm(user, "view_recibocaja", "recibocaja")
    out = ConfiguracionCxcService.obtener(user)
    assert out["data"]["ajuste_al_peso"] == Decimal("0")


@pytest.mark.django_db
def test_registrar_crea_configuracion_y_obtener_la_expone():
    """POST lógico: persiste el tope y GET lo devuelve para uso en validaciones de recibo."""
    user = UserFactory()
    _grant_perm(user, "view_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    ConfiguracionCxcService.registrar(user, {"ajuste_al_peso": "4.5"})
    out = ConfiguracionCxcService.obtener(user)
    assert out["data"]["ajuste_al_peso"] == Decimal("4.5")
    row = ConfiguracionGeneral.objects.filter(
        configuracion=CONFIG_KEY_AJUSTE_PESO
    ).first()
    assert row is not None
    assert row.valor_texto == "4.5"


@pytest.mark.django_db
def test_registrar_actualiza_registro_existente_sin_duplicar_filas():
    """Si ya existe cxc_ajuste_al_peso, un nuevo registro solo actualiza la misma clave."""
    user = UserFactory()
    _grant_perm(user, "view_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    ConfiguracionCxcService.registrar(user, {"ajuste_al_peso": "1"})
    ConfiguracionCxcService.registrar(user, {"ajuste_al_peso": "3"})
    assert (
        ConfiguracionGeneral.objects.filter(
            configuracion=CONFIG_KEY_AJUSTE_PESO
        ).count()
        == 1
    )
    assert ConfiguracionCxcService.get_ajuste_al_peso() == Decimal("3")


@pytest.mark.django_db
def test_registrar_sin_campo_ajuste_lanza_cfg012():
    """El payload debe incluir ajuste_al_peso; si falta, error de configuración uniforme."""
    user = UserFactory()
    _grant_perm(user, "change_recibocaja", "recibocaja")
    with pytest.raises(CxcCatalogoError) as exc_info:
        ConfiguracionCxcService.registrar(user, {})
    assert exc_info.value.detail["errors"][0]["code"] == "CFG-012"


@pytest.mark.django_db
def test_registrar_ajuste_negativo_lanza_cfg012():
    """Valores negativos no son un tope válido de tolerancia."""
    user = UserFactory()
    _grant_perm(user, "change_recibocaja", "recibocaja")
    with pytest.raises(CxcCatalogoError) as exc_info:
        ConfiguracionCxcService.registrar(user, {"ajuste_al_peso": "-1"})
    assert exc_info.value.detail["errors"][0]["code"] == "CFG-012"


@pytest.mark.django_db
def test_obtener_sin_permiso_devuelve_cxcrec001():
    """Lectura de configuración exige view_recibocaja como el resto de APIs CxC."""
    user = UserFactory()
    with pytest.raises(CxcCatalogoError) as exc_info:
        ConfiguracionCxcService.obtener(user)
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_001"
    assert exc_info.value.status_code == 403
