"""Reglas tipo cuenta (Mayor/Detalle) según nivel jerárquico del código."""

import pytest

from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory

URL = "/api/contabilidad/plan-de-cuentas/"


def _payload(**overrides):
    from ewoa.contabilidad.models.plan_de_cuentas import NaturalezaChoices

    data = {
        "cuenta_contable": "1",
        "descripcion": "Activos",
        "tipo_cuenta": TipoCuentaChoices.MAYOR,
        "naturaleza": NaturalezaChoices.DEBITO,
        "requiere_nit": False,
        "requiere_centro_costo": False,
        "cuenta_padre_id": None,
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
@pytest.mark.parametrize("codigo", ["1", "11", "1105"])
def test_create_rechaza_detalle_en_clase_grupo_o_cuenta(api_client, admin, codigo):
    api_client.force_authenticate(user=admin)
    if len(codigo) > 1:
        padre_codigo = codigo[:-2] if len(codigo) > 2 else codigo[:1]
        padre = PlanDeCuentasFactory(
            cuenta_contable=padre_codigo,
            tipo_cuenta=TipoCuentaChoices.MAYOR,
        )
        overrides = {"cuenta_contable": codigo, "cuenta_padre_id": padre.id}
    else:
        overrides = {"cuenta_contable": codigo}

    response = api_client.post(
        URL,
        _payload(**overrides, tipo_cuenta=TipoCuentaChoices.DETALLE),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert response.data["errors"][0]["field"] == "tipo_cuenta"


@pytest.mark.django_db
def test_create_subcuenta_mayor_ok(api_client, admin):
    """Subcuenta 6 dígitos puede ser Mayor para agrupar auxiliares."""
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)

    response = api_client.post(
        URL,
        _payload(
            cuenta_contable="110505",
            descripcion="Caja agrupadora",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre_id=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["tipo_cuenta"] == TipoCuentaChoices.MAYOR


@pytest.mark.django_db
def test_create_subcuenta_detalle_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)

    response = api_client.post(
        URL,
        _payload(
            cuenta_contable="110505",
            descripcion="Caja",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre_id=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["tipo_cuenta"] == TipoCuentaChoices.DETALLE


@pytest.mark.django_db
def test_create_auxiliar_bajo_subcuenta_mayor(api_client, admin):
    """Auxiliar 8 dígitos bajo subcuenta Mayor (caso 11050501 bajo 110505)."""
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)
    subcuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=cuenta,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )

    response = api_client.post(
        URL,
        _payload(
            cuenta_contable="11050501",
            descripcion="Caja mayor insumos",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre_id=subcuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["cuenta_contable"] == "11050501"
    assert response.data["data"]["tipo_cuenta"] == TipoCuentaChoices.DETALLE


@pytest.mark.django_db
@pytest.mark.parametrize(
    "codigo,padre_codigo",
    [
        ("11", "1"),
        ("1105", "11"),
    ],
)
def test_create_niveles_hasta_cuenta_solo_mayor(
    api_client, admin, codigo, padre_codigo
):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(
        cuenta_contable=padre_codigo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable=codigo,
            descripcion=f"Cuenta {codigo}",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_padre_id=padre.id,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["tipo_cuenta"] == TipoCuentaChoices.MAYOR


@pytest.mark.django_db
def test_no_permite_cuenta_detalle_si_tiene_subcuentas(api_client, admin):
    """Una cuenta con subcuentas no puede ser ni cambiar a tipo Detalle."""
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)
    subcuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=cuenta,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    PlanDeCuentasFactory(
        cuenta_contable="11050501",
        cuenta_padre=subcuenta,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )

    # Intentar modificar subcuenta a Detalle debe ser rechazado
    response = api_client.put(
        f"{URL}{subcuenta.id}/",
        _payload(
            cuenta_contable="110505",
            descripcion="Caja general",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_padre_id=cuenta.id,
        ),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["field"] == "tipo_cuenta"
    msg = response.data["errors"][0]["message"].lower()
    assert (
        "no se puede modificar el tipo de una cuenta mayor" in msg
        or "subcuentas" in msg
    )
