import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import PlanDeCuentasPermissionError
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/plan-de-cuentas/"


def _payload_for(cuenta, **overrides):
    data = {
        "cuenta_contable": cuenta.cuenta_contable,
        "descripcion": cuenta.descripcion,
        "tipo_cuenta": cuenta.tipo_cuenta,
        "naturaleza": cuenta.naturaleza,
        "requiere_nit": cuenta.requiere_nit,
        "requiere_centro_costo": cuenta.requiere_centro_costo,
        "cuenta_padre_id": cuenta.cuenta_padre_id,
        "activo": cuenta.activo,
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_update_ok_retorna_200(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, descripcion="Caja general actualizada"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["message"] == "Cuenta Contable actualizada exitosamente"
    assert response.data["data"]["descripcion"] == "Caja general actualizada"


@pytest.mark.django_db
def test_update_naturaleza_ok(api_client, admin):
    """PC-04: editar naturaleza sin movimientos (solo cuenta detalle)."""
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    cuenta.naturaleza = NaturalezaChoices.DEBITO
    cuenta.save(update_fields=["naturaleza"])
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, naturaleza=NaturalezaChoices.CREDITO),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["naturaleza"] == NaturalezaChoices.CREDITO


@pytest.mark.django_db
def test_update_mayor_solo_descripcion(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(
        cuenta_contable="1", cuenta_padre=None, tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    grupo = PlanDeCuentasFactory(
        cuenta_contable="97",
        cuenta_padre=raiz,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    cuenta_padre = PlanDeCuentasFactory(
        cuenta_contable="9710",
        cuenta_padre=grupo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="971011",
        cuenta_padre=cuenta_padre,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        descripcion="Mayor subcuenta",
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, descripcion="Mayor subcuenta actualizada"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["descripcion"] == "Mayor subcuenta actualizada"


@pytest.mark.django_db
def test_update_mayor_rechaza_naturaleza(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(
        cuenta_contable="1", cuenta_padre=None, tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11",
        cuenta_padre=raiz,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        naturaleza=NaturalezaChoices.DEBITO,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, naturaleza=NaturalezaChoices.CREDITO),
        format="json",
    )
    assert response.status_code == 400
    err = response.data["errors"][0]
    assert err["code"] == "PUC_006"
    assert err["field"] == "naturaleza"


@pytest.mark.django_db
def test_update_naturaleza_rechaza_con_movimientos(api_client, admin, monkeypatch):
    """PC-05: no permitir D↔C si la cuenta ya tiene movimientos."""
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: True,
    )
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    cuenta.naturaleza = NaturalezaChoices.DEBITO
    cuenta.save(update_fields=["naturaleza"])
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, naturaleza=NaturalezaChoices.CREDITO),
        format="json",
    )
    assert response.status_code == 400
    err = response.data["errors"][0]
    assert err["code"] == "PUC_006"
    assert err["field"] == "naturaleza"
    assert "naturaleza" in err["message"].lower()


def _cuenta_detalle_sin_movimientos():
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    cuenta_nivel = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)
    return PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=cuenta_nivel,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )


@pytest.mark.parametrize(
    "codigo_cuenta",
    ["1", "11", "1105"],
)
@pytest.mark.django_db
def test_update_permite_descripcion_hasta_4_digitos(api_client, admin, codigo_cuenta):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentas.objects.filter(
        cuenta_contable="1"
    ).first() or PlanDeCuentasFactory(
        cuenta_contable="1", cuenta_padre=None, tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    padre_11 = PlanDeCuentas.objects.filter(
        cuenta_contable="11"
    ).first() or PlanDeCuentasFactory(
        cuenta_contable="11",
        cuenta_padre=raiz,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    padres = {
        "1": None,
        "11": raiz,
        "1105": padre_11,
    }
    cuenta = PlanDeCuentas.objects.filter(cuenta_contable=codigo_cuenta).first()
    if cuenta is None:
        cuenta = PlanDeCuentasFactory(
            cuenta_contable=codigo_cuenta,
            cuenta_padre=padres[codigo_cuenta],
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            descripcion="Nombre original",
        )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, descripcion="Nombre modificado"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["descripcion"] == "Nombre modificado"
    cuenta.refresh_from_db()
    assert cuenta.descripcion == "Nombre modificado"


@pytest.mark.django_db
def test_update_requiere_nit_ok_sin_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, requiere_nit=True),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["requiere_nit"] is True


@pytest.mark.django_db
def test_update_requiere_centro_costo_ok_sin_movimientos(
    api_client, admin, monkeypatch
):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, requiere_centro_costo=True),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["requiere_centro_costo"] is True


@pytest.mark.django_db
@pytest.mark.parametrize("campo", ["requiere_nit", "requiere_centro_costo"])
def test_update_rechaza_nit_o_centro_costo_en_cuenta_mayor(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, **{campo: True}),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert response.data["errors"][0]["field"] == campo


@pytest.mark.django_db
def test_update_cuenta_contable_ok_sin_hijas(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, cuenta_contable="110506"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["cuenta_contable"] == "110506"


@pytest.mark.django_db
def test_update_tipo_m_a_d_rechazado_en_cuenta_mayor(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=PlanDeCuentasFactory(
            cuenta_contable="1105",
            cuenta_padre=PlanDeCuentasFactory(
                cuenta_contable="11",
                cuenta_padre=PlanDeCuentasFactory(
                    cuenta_contable="1", cuenta_padre=None
                ),
            ),
        ),
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, tipo_cuenta=TipoCuentaChoices.DETALLE),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert response.data["errors"][0]["field"] == "tipo_cuenta"


@pytest.mark.django_db
def test_update_rechaza_tipo_m_a_d_en_grupo(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11",
        cuenta_padre=PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None),
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, tipo_cuenta=TipoCuentaChoices.DETALLE),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert response.data["errors"][0]["field"] == "tipo_cuenta"


@pytest.mark.django_db
def test_update_tipo_d_a_m_ok_sin_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=PlanDeCuentasFactory(
            cuenta_contable="1105",
            cuenta_padre=PlanDeCuentasFactory(
                cuenta_contable="11",
                cuenta_padre=PlanDeCuentasFactory(
                    cuenta_contable="1", cuenta_padre=None
                ),
            ),
        ),
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, tipo_cuenta=TipoCuentaChoices.MAYOR),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["tipo_cuenta"] == TipoCuentaChoices.MAYOR


@pytest.mark.django_db
def test_update_cambia_padre_valido(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo_a = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    grupo_b = PlanDeCuentasFactory(cuenta_contable="12", cuenta_padre=raiz)
    cuenta_nivel_a = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo_a)
    cuenta_nivel_b = PlanDeCuentasFactory(cuenta_contable="1205", cuenta_padre=grupo_b)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=cuenta_nivel_a,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(
            cuenta,
            cuenta_contable="120505",
            cuenta_padre_id=cuenta_nivel_b.id,
        ),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["cuenta_padre_id"] == cuenta_nivel_b.id


@pytest.mark.django_db
def test_update_sin_cuenta_padre_id_resuelve_automaticamente(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo_a = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    grupo_b = PlanDeCuentasFactory(cuenta_contable="12", cuenta_padre=raiz)
    cuenta_nivel_a = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo_a)
    PlanDeCuentasFactory(cuenta_contable="1205", cuenta_padre=grupo_b)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=cuenta_nivel_a,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    payload = _payload_for(cuenta, cuenta_contable="120505")
    payload.pop("cuenta_padre_id", None)
    response = api_client.put(f"{URL}{cuenta.id}/", payload, format="json")
    assert response.status_code == 200
    assert (
        response.data["data"]["cuenta_padre_id"]
        == PlanDeCuentas.objects.get(cuenta_contable="1205").id
    )


@pytest.mark.django_db
@pytest.mark.auditlog
def test_update_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(
        cuenta_contable="1", cuenta_padre=None, tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    grupo = PlanDeCuentasFactory(
        cuenta_contable="98", cuenta_padre=raiz, tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    cuenta_nivel = PlanDeCuentasFactory(
        cuenta_contable="9810", cuenta_padre=grupo, tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="981011",
        cuenta_padre=cuenta_nivel,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        descripcion="Original",
    )
    before = LogEntry.objects.get_for_model(type(cuenta)).count()
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, descripcion="Cambio de descripción"),
        format="json",
    )
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(type(cuenta)).count()
    assert after == before + 1


@pytest.mark.django_db
def test_update_permiso_puc001_en_servicio():
    user = UserFactory()
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    with pytest.raises(PlanDeCuentasPermissionError):
        PlanDeCuentasService.modificar(
            user=user, cuenta=cuenta, payload=_payload_for(cuenta)
        )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "campo",
    [
        "cuenta_contable",
        "descripcion",
        "tipo_cuenta",
        "naturaleza",
        "requiere_nit",
        "requiere_centro_costo",
    ],
)
def test_update_campos_requeridos(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    payload = _payload_for(cuenta)
    payload.pop(campo)
    response = api_client.put(f"{URL}{cuenta.id}/", payload, format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_no_envia_activo_conserva_valor(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None, activo=True)
    payload = _payload_for(cuenta)
    payload.pop("activo")
    response = api_client.put(f"{URL}{cuenta.id}/", payload, format="json")
    assert response.status_code == 200
    cuenta.refresh_from_db()
    assert cuenta.activo is True


@pytest.mark.django_db
def test_update_rechaza_longitud_cuenta(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, cuenta_contable="1" * 31),
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_rechaza_longitud_descripcion(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, descripcion="x" * 251),
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_rechaza_tipo_cuenta_invalido(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.put(
        f"{URL}{cuenta.id}/", _payload_for(cuenta, tipo_cuenta="X"), format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_rechaza_naturaleza_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.put(
        f"{URL}{cuenta.id}/", _payload_for(cuenta, naturaleza="X"), format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_rechaza_cuenta_formato_invalido(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    response = api_client.put(
        f"{URL}{cuenta.id}/", _payload_for(cuenta, cuenta_contable="111"), format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.put(
        f"{URL}999999/",
        _payload_for(PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)),
        format="json",
    )
    assert response.status_code == 404


@pytest.mark.django_db
def test_update_padre_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11",
        cuenta_padre=PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None),
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, cuenta_padre_id=999999),
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_padre_no_corresponde_nivel(api_client, admin):
    api_client.force_authenticate(user=admin)
    p1 = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    p2 = PlanDeCuentasFactory(cuenta_contable="2", cuenta_padre=None)
    cuenta = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=p1)
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, cuenta_contable="11", cuenta_padre_id=p2.id),
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_rechaza_cuenta_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None, activo=False)
    response = api_client.put(f"{URL}{cuenta.id}/", _payload_for(cuenta), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_007"


@pytest.mark.django_db
def test_update_permite_activar_cuenta_inactiva(api_client, admin):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(
        cuenta_contable="1305",
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="130505",
        descripcion="Clientes nacionales",
        cuenta_padre=padre,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
        requiere_nit=True,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(
            cuenta,
            descripcion="Clientes nacionales",
            activo=True,
            requiere_nit=True,
            cuenta_padre_id=padre.id,
        ),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["activo"] is True
    cuenta.refresh_from_db()
    assert cuenta.activo is True


@pytest.mark.django_db
def test_update_rechaza_si_padre_destino_esta_inactivo(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None, activo=True)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz, activo=True)
    padre = PlanDeCuentasFactory(
        cuenta_contable="1105",
        cuenta_padre=grupo,
        activo=False,
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=padre,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    response = api_client.put(f"{URL}{cuenta.id}/", _payload_for(cuenta), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_006"
    assert response.data["errors"][0]["field"] == "cuenta_padre_id"
    assert "modificar" in response.data["errors"][0]["message"].lower()
    assert "crear cuentas hijas" not in response.data["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_update_permite_reasignar_padre_activo_aunque_padre_actual_inactivo(
    api_client, admin
):
    api_client.force_authenticate(user=admin)
    padre_inactivo = PlanDeCuentasFactory(
        cuenta_contable="1", cuenta_padre=None, activo=False
    )
    padre_nuevo = PlanDeCuentasFactory(
        cuenta_contable="2", cuenta_padre=None, activo=True
    )
    grupo_inactivo = PlanDeCuentasFactory(
        cuenta_contable="21", cuenta_padre=padre_inactivo
    )
    grupo_nuevo = PlanDeCuentasFactory(cuenta_contable="22", cuenta_padre=padre_nuevo)
    cuenta_nivel_inactivo = PlanDeCuentasFactory(
        cuenta_contable="2105", cuenta_padre=grupo_inactivo
    )
    cuenta_nivel_nuevo = PlanDeCuentasFactory(
        cuenta_contable="2205", cuenta_padre=grupo_nuevo
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="210505",
        cuenta_padre=cuenta_nivel_inactivo,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(
            cuenta,
            cuenta_contable="220505",
            cuenta_padre_id=cuenta_nivel_nuevo.id,
        ),
        format="json",
    )
    assert response.status_code == 200
    cuenta.refresh_from_db()
    assert cuenta.cuenta_padre_id == cuenta_nivel_nuevo.id


@pytest.mark.django_db
def test_update_rechaza_cambiar_codigo_si_tiene_hijas(api_client, admin):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    cuenta = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=padre)
    PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=cuenta)
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, cuenta_contable="12"),
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_rechaza_unicidad_codigo(api_client, admin):
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    cuenta_nivel = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)
    a = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=cuenta_nivel,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    b = PlanDeCuentasFactory(
        cuenta_contable="110506",
        cuenta_padre=cuenta_nivel,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = api_client.put(
        f"{URL}{b.id}/",
        _payload_for(b, cuenta_contable=a.cuenta_contable),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_002"


@pytest.mark.django_db
def test_update_rechaza_tipo_m_a_d_si_tiene_hijas(api_client, admin):
    api_client.force_authenticate(user=admin)
    padre = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11", cuenta_padre=padre, tipo_cuenta=TipoCuentaChoices.MAYOR
    )
    PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=cuenta)
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, tipo_cuenta=TipoCuentaChoices.DETALLE),
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_update_tipo_d_a_m_ok_en_subcuenta_sin_movimientos(
    api_client, admin, monkeypatch
):
    """Subcuenta (6 dígitos): Detalle → Mayor permitido si no hay movimientos."""
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: False,
    )
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    cuenta_nivel = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=cuenta_nivel,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, tipo_cuenta=TipoCuentaChoices.MAYOR),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["tipo_cuenta"] == TipoCuentaChoices.MAYOR


@pytest.mark.django_db
def test_update_rechaza_tipo_d_a_m_con_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: True,
    )
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11",
        cuenta_padre=PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None),
        tipo_cuenta=TipoCuentaChoices.DETALLE,
    )
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, tipo_cuenta=TipoCuentaChoices.MAYOR),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_005"


@pytest.mark.django_db
def test_update_rechaza_requiere_nit_con_movimientos(api_client, admin, monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: True,
    )
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, requiere_nit=True),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_005"


@pytest.mark.django_db
def test_update_rechaza_requiere_centro_costo_con_movimientos(
    api_client, admin, monkeypatch
):
    monkeypatch.setattr(
        "ewoa.contabilidad.services.plan_de_cuentas_service._tiene_movimientos_asociados",
        lambda _cuenta: True,
    )
    api_client.force_authenticate(user=admin)
    cuenta = _cuenta_detalle_sin_movimientos()
    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, requiere_centro_costo=True),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "PUC_005"
