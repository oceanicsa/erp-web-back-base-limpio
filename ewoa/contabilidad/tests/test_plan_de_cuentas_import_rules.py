import pytest

from ewoa.contabilidad.errors import PlanDeCuentasDatosInvalidosError
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.importer.models.contabilidad import ImportarContabilidadPlanDeCuentas
from ewoa.importer.models.interface import ImportModelInterface


@pytest.mark.django_db
def test_import_falla_validacion_no_marca_imported():
    """Si add_or_create falla, imported debe permanecer False (sin falso positivo)."""
    padre = PlanDeCuentasFactory(
        cuenta_contable="12", tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    fila = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="1105",
        descripcion="Cuenta inválida jerarquía",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_padre_contable=padre.cuenta_contable,
        imported=False,
    )

    with pytest.raises(PlanDeCuentasDatosInvalidosError):
        fila.add_or_create(save_import_instance=True)

    fila.refresh_from_db()
    assert fila.imported is False


@pytest.mark.django_db
def test_import_aplica_regla_jerarquia_servicio():
    padre = PlanDeCuentasFactory(
        cuenta_contable="12", tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    fila = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="1105",
        descripcion="Cuenta importada",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_padre_contable=padre.cuenta_contable,
    )

    with pytest.raises(PlanDeCuentasDatosInvalidosError):
        fila.add_or_create()

    fila.refresh_from_db()
    assert fila.imported is False


@pytest.mark.django_db
@pytest.mark.parametrize(
    "codigo,padre_codigo",
    [
        ("11", "1"),
        ("1105", "11"),
        ("110505", "1105"),
    ],
)
def test_import_sin_cuenta_padre_contable_resuelve_automaticamente(
    codigo, padre_codigo
):
    PlanDeCuentasFactory(
        cuenta_contable=padre_codigo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    tipo = "D" if len(codigo) >= 6 else "M"
    fila = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable=codigo,
        descripcion=f"Cuenta {codigo}",
        tipo_cuenta=tipo,
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
    )

    cuenta = fila.add_or_create()

    assert cuenta.cuenta_contable == codigo
    assert cuenta.cuenta_padre.cuenta_contable == padre_codigo
    fila.refresh_from_db()
    assert fila.imported is True


@pytest.mark.django_db
def test_import_rechaza_si_cuenta_padre_contable_no_corresponde():
    fila = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="11",
        descripcion="Grupo importado",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_padre_contable="999",
    )

    with pytest.raises(PlanDeCuentasDatosInvalidosError) as exc:
        fila.add_or_create()

    assert exc.value.detail["errors"][0]["field"] == "cuenta_padre_contable"
    assert "Debe ser 1" in str(exc.value.detail["errors"][0]["message"])


@pytest.mark.django_db
def test_import_rechaza_si_cuenta_padre_auto_resuelta_no_existe():
    fila = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="11",
        descripcion="Grupo importado",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
    )

    with pytest.raises(PlanDeCuentasDatosInvalidosError) as exc:
        fila.add_or_create()

    assert exc.value.detail["errors"][0]["field"] == "cuenta_padre_id"


@pytest.mark.django_db
def test_import_batch_mismo_excel_crea_padre_antes_que_hijo():
    """Padre e hijo en el mismo archivo: orden jerárquico al importar."""
    PlanDeCuentasFactory(cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR)
    fila_padre = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="1110",
        descripcion="BANCOS",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_padre_contable="11",
    )
    fila_hijo = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="111005",
        descripcion="MONEDA NACIONAL",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_padre_contable="1110",
    )
    PlanDeCuentasFactory(cuenta_contable="11", tipo_cuenta=TipoCuentaChoices.MAYOR)

    fila_padre.add_or_create()
    cuenta_hijo = fila_hijo.add_or_create()

    assert cuenta_hijo.cuenta_padre.cuenta_contable == "1110"


@pytest.mark.django_db
def test_import_crea_cuenta_valida_con_mismas_reglas():
    PlanDeCuentasFactory(cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR)
    fila = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="11",
        descripcion="Grupo importado",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_padre_contable="1",
    )

    cuenta = fila.add_or_create()

    assert cuenta.cuenta_contable == "11"
    assert cuenta.cuenta_padre.cuenta_contable == "1"
    assert cuenta.activo is True
    fila.refresh_from_db()
    assert fila.imported is True


@pytest.mark.django_db
@pytest.mark.parametrize("campo", ["requiere_nit", "requiere_centro_costo"])
def test_import_rechaza_nit_o_centro_costo_en_cuenta_mayor(campo):
    data = {
        "cuenta_contable": "1",
        "descripcion": "Clase importada",
        "tipo_cuenta": "M",
        "naturaleza": "D",
        "requiere_nit": False,
        "requiere_centro_costo": False,
    }
    data[campo] = True
    fila = ImportarContabilidadPlanDeCuentas.objects.create(**data)

    with pytest.raises(PlanDeCuentasDatosInvalidosError) as exc:
        fila.add_or_create()

    assert exc.value.detail["errors"][0]["field"] == campo


@pytest.mark.django_db
def test_import_rechaza_duplicado_como_fila_existente():
    PlanDeCuentasFactory(cuenta_contable="1", tipo_cuenta=TipoCuentaChoices.MAYOR)
    fila = ImportarContabilidadPlanDeCuentas.objects.create(
        cuenta_contable="1",
        descripcion="Clase duplicada",
        tipo_cuenta="M",
        naturaleza="D",
        requiere_nit=False,
        requiere_centro_costo=False,
    )

    with pytest.raises(ImportModelInterface.FoundExistingInstance):
        fila.add_or_create()
