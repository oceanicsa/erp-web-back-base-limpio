"""Pruebas — modificación de cuentas concepto información exógena DIAN (tenant ERP)."""

import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaConceptoFactory,
    DianExogenaCuentaContableFactory,
    DianExogenaFormatoFactory,
)
from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
    seed_columnas_destino_formato,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informacion-exogena/cuenta/"


def _payload(concepto_id, cuenta_id, **overrides):
    data = {
        "concepto": concepto_id,
        "cuenta_contable": cuenta_id,
        "modo_calculo_valor": "I",
    }
    data.update(overrides)
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


def _error_field(response):
    return response.data["errors"][0]["field"]


def _cuenta_detalle(**overrides):
    defaults = {"tipo_cuenta": TipoCuentaChoices.DETALLE, "activo": True}
    defaults.update(overrides)
    return PlanDeCuentasFactory(**defaults)


@pytest.mark.django_db
def test_modificacion_exitosa_retorna_200(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(modo_calculo_valor="I")
    nueva_cuenta = _cuenta_detalle(
        cuenta_contable="236540",
        descripcion="Retención servicios",
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            nueva_cuenta.id,
            modo_calculo_valor="CD",
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["message"] == "Cuenta Concepto modificada exitosamente"
    data = response.data["data"]
    assert data["concepto"] == registro.concepto_id
    assert data["cuenta_contable"] == nueva_cuenta.id
    assert data["cuenta_contable_cod"] == "236540"
    assert data["cuenta_contable_desc"] == "Retención servicios"
    assert data["columna_destino"] is None
    assert data["modo_calculo_valor"] == "CD"
    registro.refresh_from_db()
    assert registro.cuenta_contable_id == nueva_cuenta.id
    assert registro.modo_calculo_valor == "CD"


@pytest.mark.django_db
def test_modificacion_solo_columna_destino(api_client, admin):
    api_client.force_authenticate(user=admin)
    formato = DianExogenaFormatoFactory(formato=1001)
    seed_columnas_destino_formato(formato)
    concepto = DianExogenaConceptoFactory(formato=formato)
    registro = DianExogenaCuentaContableFactory(
        concepto=concepto,
        columna_destino="M",
        modo_calculo_valor="D",
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            columna_destino="N",
            modo_calculo_valor="D",
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["columna_destino"] == "N"


@pytest.mark.django_db
def test_modificacion_identificador_nulo_lo_elimina(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(columna_destino="M")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            columna_destino=None,
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["columna_destino"] is None
    registro.refresh_from_db()
    assert registro.columna_destino is None


@pytest.mark.django_db
def test_modificacion_sin_identificador_conserva_valor(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(columna_destino="N")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(registro.concepto_id, registro.cuenta_contable_id),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["columna_destino"] == "N"


@pytest.mark.django_db
def test_modificacion_modo_calculo(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(modo_calculo_valor="I")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            modo_calculo_valor="DC",
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["modo_calculo_valor"] == "DC"


@pytest.mark.django_db
def test_modificacion_cuenta_contable_nueva(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()
    nueva_cuenta = _cuenta_detalle(cuenta_contable="236595")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(registro.concepto_id, nueva_cuenta.id),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["cuenta_contable"] == nueva_cuenta.id


@pytest.mark.django_db
def test_modificacion_concepto_nuevo(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()
    nuevo_concepto = DianExogenaConceptoFactory(activo=True)

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(nuevo_concepto.id, registro.cuenta_contable_id),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["concepto"] == nuevo_concepto.id


@pytest.mark.django_db
def test_modificacion_sin_permiso_exocue_001(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    registro = DianExogenaCuentaContableFactory(modo_calculo_valor="I")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            modo_calculo_valor="D",
        ),
        format="json",
    )

    assert response.status_code == 403
    assert _error_code(response) == "EXOCUE_001"
    registro.refresh_from_db()
    assert registro.modo_calculo_valor == "I"


@pytest.mark.django_db
def test_modificacion_id_inexistente_exocue_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta = _cuenta_detalle()

    response = api_client.put(
        f"{URL}999999/",
        _payload(concepto.id, cuenta.id),
        format="json",
    )

    assert response.status_code == 404
    assert _error_code(response) == "EXOCUE_003"


@pytest.mark.django_db
@pytest.mark.parametrize("campo", ["concepto", "cuenta_contable", "modo_calculo_valor"])
def test_modificacion_campo_requerido_exocue_004(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()
    payload = _payload(registro.concepto_id, registro.cuenta_contable_id)
    del payload[campo]

    response = api_client.put(f"{URL}{registro.id}/", payload, format="json")

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_004"
    assert _error_field(response) == campo


@pytest.mark.django_db
def test_modificacion_modo_calculo_vacio_exocue_004(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            modo_calculo_valor="   ",
        ),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_004"
    assert _error_field(response) == "modo_calculo_valor"


@pytest.mark.django_db
def test_modificacion_concepto_inexistente_exocon_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(999999, registro.cuenta_contable_id),
        format="json",
    )

    assert response.status_code == 404
    assert _error_code(response) == "EXOCON_003"


@pytest.mark.django_db
def test_modificacion_concepto_inactivo_exocon_007(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()
    concepto_inactivo = DianExogenaConceptoFactory(activo=False)

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(concepto_inactivo.id, registro.cuenta_contable_id),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCON_007"


@pytest.mark.django_db
def test_modificacion_cuenta_inexistente_puc_003(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(registro.concepto_id, 999999),
        format="json",
    )

    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_modificacion_cuenta_inactiva_puc_007(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory()
    cuenta_inactiva = _cuenta_detalle(activo=False)

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(registro.concepto_id, cuenta_inactiva.id),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_modificacion_combinacion_duplicada_exocue_002(api_client, admin):
    api_client.force_authenticate(user=admin)
    concepto = DianExogenaConceptoFactory(activo=True)
    cuenta_a = _cuenta_detalle(cuenta_contable="236505")
    cuenta_b = _cuenta_detalle(cuenta_contable="236510")
    DianExogenaCuentaContableFactory(concepto=concepto, cuenta_contable=cuenta_a)
    registro = DianExogenaCuentaContableFactory(
        concepto=concepto,
        cuenta_contable=cuenta_b,
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(concepto.id, cuenta_a.id),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_002"
    registro.refresh_from_db()
    assert registro.cuenta_contable_id == cuenta_b.id


@pytest.mark.django_db
def test_modificacion_misma_combinacion_permitida(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(modo_calculo_valor="I")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            modo_calculo_valor="C",
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["modo_calculo_valor"] == "C"


@pytest.mark.django_db
def test_modificacion_columna_destino_invalida_exocue_005(api_client, admin):
    api_client.force_authenticate(user=admin)
    formato = DianExogenaFormatoFactory(formato=1001)
    seed_columnas_destino_formato(formato)
    concepto = DianExogenaConceptoFactory(formato=formato)
    registro = DianExogenaCuentaContableFactory(
        concepto=concepto,
        columna_destino="M",
    )

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            columna_destino="ZZ",
        ),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_005"
    assert _error_field(response) == "columna_destino"
    registro.refresh_from_db()
    assert registro.columna_destino == "M"


@pytest.mark.django_db
def test_modificacion_columna_destino_vacia_permitida(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(columna_destino="M")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            columna_destino="",
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["columna_destino"] is None


@pytest.mark.django_db
def test_modificacion_columna_destino_valida_permitida(api_client, admin):
    api_client.force_authenticate(user=admin)
    formato = DianExogenaFormatoFactory(formato=1001)
    seed_columnas_destino_formato(formato)
    concepto = DianExogenaConceptoFactory(formato=formato)
    registro = DianExogenaCuentaContableFactory(concepto=concepto)

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            columna_destino="N",
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["columna_destino"] == "N"


@pytest.mark.django_db
def test_modificacion_modo_calculo_invalido_exocue_004(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(modo_calculo_valor="I")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            modo_calculo_valor="X",
        ),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "EXOCUE_004"
    registro.refresh_from_db()
    assert registro.modo_calculo_valor == "I"


@pytest.mark.django_db
@pytest.mark.parametrize("modo", ["I", "D", "C", "DC", "CD"])
def test_modificacion_modos_calculo_validos(api_client, admin, modo):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(modo_calculo_valor="I")

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            modo_calculo_valor=modo,
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["modo_calculo_valor"] == modo


@pytest.mark.django_db
@pytest.mark.auditlog
def test_modificacion_exitosa_registra_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = DianExogenaCuentaContableFactory(modo_calculo_valor="I")
    before = LogEntry.objects.count()

    response = api_client.put(
        f"{URL}{registro.id}/",
        _payload(
            registro.concepto_id,
            registro.cuenta_contable_id,
            modo_calculo_valor="D",
        ),
        format="json",
    )

    assert response.status_code == 200
    assert LogEntry.objects.count() == before + 1
