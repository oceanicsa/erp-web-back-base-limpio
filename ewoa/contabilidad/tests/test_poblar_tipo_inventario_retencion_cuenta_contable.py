import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.services.poblar_tipo_inventario_retencion_cuenta_contable_loader import (
    poblar_tipo_inventario_retencion_cuenta_contable,
    retenciones_tipo_inventario_ya_cargadas,
)
from ewoa.inventory.models.grupo import Grupo


@pytest.fixture
def puc_cargado(db):
    call_command("poblar_plan_de_cuentas")


@pytest.mark.django_db
def test_poblar_retenciones_no_siembra_por_defecto(puc_cargado):
    """Retención por grupo la decide el cliente; seed vacío."""
    resultado = poblar_tipo_inventario_retencion_cuenta_contable()

    assert resultado.creadas == 0
    assert resultado.actualizadas == 0
    assert TipoInventarioRetencionCuentaContable.objects.count() == 0
    assert any("Sin plantillas" in a for a in resultado.advertencias)
    assert not Grupo.objects.filter(descripcion="Mercancía").exists()
    assert not Grupo.objects.filter(descripcion="Servicio").exists()
    assert not Grupo.objects.filter(descripcion="Materia prima").exists()


@pytest.mark.django_db
def test_poblar_retenciones_idempotente_sin_plantillas(puc_cargado):
    poblar_tipo_inventario_retencion_cuenta_contable()
    resultado = poblar_tipo_inventario_retencion_cuenta_contable()

    assert resultado.creadas == 0
    assert TipoInventarioRetencionCuentaContable.objects.count() == 0
    # Sin plantillas activas, "ya cargadas" es True (0 >= 0).
    assert retenciones_tipo_inventario_ya_cargadas()


@pytest.mark.django_db
def test_comando_poblar_tipo_inventario_retencion_cuenta_contable(puc_cargado):
    call_command("poblar_tipo_inventario_retencion_cuenta_contable")
    assert TipoInventarioRetencionCuentaContable.objects.count() == 0
