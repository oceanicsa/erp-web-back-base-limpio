import pytest

from ewoa.contabilidad.errors import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    TipoCuentaChoices,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.errors.errores_tipo_inventario import (
    TipoInventarioInactiveError,
    TipoInventarioNotFoundError,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario


@pytest.mark.django_db
class TestPlanDeCuentasPropiedades:
    def test_es_tipo_detalle(self):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        assert cuenta.es_tipo_detalle is True
        assert cuenta.es_tipo_mayor is False

    def test_es_tipo_mayor(self):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.MAYOR)
        assert cuenta.es_tipo_mayor is True
        assert cuenta.es_tipo_detalle is False

    def test_es_naturaleza_debito_y_credito(self):
        debito = PlanDeCuentasFactory(naturaleza=NaturalezaChoices.DEBITO)
        credito = PlanDeCuentasFactory(naturaleza=NaturalezaChoices.CREDITO)
        assert debito.es_naturaleza_debito is True
        assert debito.es_naturaleza_credito is False
        assert credito.es_naturaleza_credito is True
        assert credito.es_naturaleza_debito is False


@pytest.mark.django_db
class TestPlanDeCuentasServiceResolver:
    def test_resolver_cuenta_detalle_activa_ok(self):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=True,
        )
        resultado = PlanDeCuentasService.resolver_cuenta_detalle_activa(cuenta.id)
        assert resultado.pk == cuenta.pk

    def test_resolver_cuenta_detalle_activa_rechaza_mayor(self):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            activo=True,
        )
        with pytest.raises(PlanDeCuentasTipoMovimientoRequeridaError):
            PlanDeCuentasService.resolver_cuenta_detalle_activa(cuenta.id)

    def test_resolver_cuenta_detalle_activa_rechaza_inactiva(self):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=False,
        )
        with pytest.raises(PlanDeCuentasInactivaError):
            PlanDeCuentasService.resolver_cuenta_detalle_activa(cuenta.id)

    def test_resolver_cuenta_detalle_activa_rechaza_inexistente(self):
        with pytest.raises(PlanDeCuentasNoEncontradaError):
            PlanDeCuentasService.resolver_cuenta_detalle_activa(999999)


@pytest.mark.django_db
class TestTipoDeInventarioResolver:
    def test_resolver_tipo_inventario_activo_ok(self):
        tipo = TipoDeInventarioFactory(activo=True)
        resultado = TipoDeInventario.resolver_tipo_inventario_activo(tipo.id)
        assert resultado.pk == tipo.pk

    def test_resolver_tipo_inventario_activo_rechaza_inactivo(self):
        tipo = TipoDeInventarioFactory(activo=False)
        with pytest.raises(TipoInventarioInactiveError):
            TipoDeInventario.resolver_tipo_inventario_activo(tipo.id)

    def test_resolver_tipo_inventario_activo_rechaza_inexistente(self):
        with pytest.raises(TipoInventarioNotFoundError):
            TipoDeInventario.resolver_tipo_inventario_activo(999999)
