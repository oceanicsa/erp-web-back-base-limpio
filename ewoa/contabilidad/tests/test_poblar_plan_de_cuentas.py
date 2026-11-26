import os

import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.services.poblar_plan_de_cuentas_loader import (
    cargar_plan_de_cuentas_desde_csv,
    puc_ya_cargado,
    ruta_csv_puc,
)


@pytest.mark.django_db
def test_poblar_plan_de_cuentas_carga_puc_completo():
    assert PlanDeCuentas.objects.count() == 0

    call_command("poblar_plan_de_cuentas")

    assert PlanDeCuentas.objects.count() == 2762
    assert puc_ya_cargado()

    activo = PlanDeCuentas.objects.get(cuenta_contable="1")
    assert activo.descripcion == "Activo"
    assert activo.tipo_cuenta == TipoCuentaChoices.MAYOR
    assert activo.requiere_nit is False
    assert activo.cuenta_padre_id is None

    grupo = PlanDeCuentas.objects.get(cuenta_contable="11")
    assert grupo.tipo_cuenta == TipoCuentaChoices.MAYOR
    assert grupo.cuenta_padre.cuenta_contable == "1"

    subcuenta = PlanDeCuentas.objects.get(cuenta_contable="110505")
    assert subcuenta.tipo_cuenta == TipoCuentaChoices.DETALLE
    assert subcuenta.cuenta_padre.cuenta_contable == "1105"

    # Cuentas de 8 dígitos del PUC exportado (p. ej. inventarios desglosados).
    assert PlanDeCuentas.objects.filter(cuenta_contable="14050501").exists()
    assert (
        PlanDeCuentas.objects.get(cuenta_contable="14350504").descripcion == "BIENES 5%"
    )
    assert not PlanDeCuentas.objects.filter(cuenta_contable="14350510").exists()
    reteica = PlanDeCuentas.objects.get(cuenta_contable="236801")
    assert reteica.tipo_cuenta == TipoCuentaChoices.DETALLE
    assert not PlanDeCuentas.objects.filter(cuenta_contable="236805").exists()

    # IBUA/ICUI: auxiliares bajo 240899 (no huérfanas / no como mayor de 2408).
    padre_ibua_icui = PlanDeCuentas.objects.get(cuenta_contable="240899")
    assert padre_ibua_icui.descripcion == "IMPUESTOS IBUA E ICUI"
    assert padre_ibua_icui.tipo_cuenta == TipoCuentaChoices.DETALLE
    assert padre_ibua_icui.cuenta_padre.cuenta_contable == "2408"
    ibua = PlanDeCuentas.objects.get(cuenta_contable="24089901")
    assert ibua.tipo_cuenta == TipoCuentaChoices.DETALLE
    assert ibua.cuenta_padre_id == padre_ibua_icui.id
    assert ibua.requiere_nit is True
    icui = PlanDeCuentas.objects.get(cuenta_contable="24089902")
    assert icui.tipo_cuenta == TipoCuentaChoices.DETALLE
    assert icui.cuenta_padre_id == padre_ibua_icui.id
    assert icui.requiere_nit is True

    # 417501 cuenta devoluciones debe ser Mayor porque tiene subcuentas (41750101, etc.)
    devoluciones = PlanDeCuentas.objects.get(cuenta_contable="417501")
    assert devoluciones.tipo_cuenta == TipoCuentaChoices.MAYOR
    assert devoluciones.requiere_nit is False
    assert devoluciones.requiere_centro_costo is False

    sub_devoluciones = PlanDeCuentas.objects.get(cuenta_contable="41750101")
    assert sub_devoluciones.tipo_cuenta == TipoCuentaChoices.DETALLE
    assert sub_devoluciones.requiere_nit is True
    assert sub_devoluciones.requiere_centro_costo is True
    assert sub_devoluciones.cuenta_padre_id == devoluciones.id

    # Todas las cuentas de detalle de las clases 4, 5, 6 y 7 deben pedir NIT y centro de costo
    for cuenta_det in PlanDeCuentas.objects.filter(
        cuenta_contable__regex=r"^[4567]",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    ):
        assert cuenta_det.requiere_nit is True, f"{cuenta_det.cuenta_contable} sin NIT"
        assert (
            cuenta_det.requiere_centro_costo is True
        ), f"{cuenta_det.cuenta_contable} sin CC"


@pytest.mark.django_db
def test_poblar_plan_de_cuentas_salta_si_ya_existe():
    call_command("poblar_plan_de_cuentas")
    count_antes = PlanDeCuentas.objects.count()

    call_command("poblar_plan_de_cuentas")

    assert PlanDeCuentas.objects.count() == count_antes


@pytest.mark.django_db
def test_poblar_plan_de_cuentas_force_recarga():
    call_command("poblar_plan_de_cuentas")
    PlanDeCuentas.objects.filter(cuenta_contable="1").update(descripcion="Temporal")

    call_command("poblar_plan_de_cuentas", force=True)

    assert PlanDeCuentas.objects.get(cuenta_contable="1").descripcion == "Activo"


@pytest.mark.django_db
def test_mayor_no_requiere_nit_ni_centro_costo():
    call_command("poblar_plan_de_cuentas")

    cuenta_mayor = PlanDeCuentas.objects.get(cuenta_contable="11")
    assert cuenta_mayor.requiere_nit is False
    assert cuenta_mayor.requiere_centro_costo is False


@pytest.mark.django_db
def test_detalle_respeta_requiere_nit_del_csv():
    call_command("poblar_plan_de_cuentas")

    cuenta = PlanDeCuentas.objects.get(cuenta_contable="112505")
    assert cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE
    assert cuenta.requiere_nit is True


@pytest.mark.django_db
def test_archivos_puc_existen():
    from django.apps import apps

    app_path = apps.get_app_config("contabilidad").path
    csv_path = os.path.join(app_path, "sql", "PUC.csv")
    sql_path = os.path.join(app_path, "sql", "poblar_plan_de_cuentas.sql")
    assert os.path.exists(csv_path)
    assert os.path.exists(sql_path)
    assert os.path.normpath(ruta_csv_puc()) == os.path.normpath(csv_path)


@pytest.mark.django_db
def test_loader_directo():
    procesados, total = cargar_plan_de_cuentas_desde_csv()
    assert procesados == 2762
    assert total == 2762
