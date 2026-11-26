"""Pruebas — verificación y organización de saldos contables."""

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_verificacion_saldos_contables import (
    SaldoContablePermissionError,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.models.tmp_saldo_contabilidad_verificacion import (
    TmpSaldoContabilidadVerificacion,
)
from ewoa.contabilidad.services.verificacion_saldos_contables_service import (
    VerificacionSaldosContablesService,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
)
from ewoa.core.tests.factories import CentroDeCostoFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/saldos/verificar/"


@pytest.fixture(autouse=True)
def _instalar_triggers_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)
    call_command("instalar_trigger_verificacion_saldos_contables", verbosity=0)


@pytest.fixture(autouse=True)
def _usar_db_default_en_verificacion(monkeypatch):
    """En tests no hay tenant: la verificación corre sobre la BD default."""
    monkeypatch.setattr(
        VerificacionSaldosContablesService,
        "_resolver_db_alias",
        staticmethod(lambda user: "default"),
    )


def _identificador() -> str:
    return datetime.now().strftime("%Y%m%d%H%M%S")


def _error_code(response):
    return response.data["errors"][0]["code"]


def _grant_permiso_verificar(user):
    perm = Permission.objects.get(
        codename="add_tmpsaldocontabilidadverificacion",
        content_type__app_label="contabilidad",
        content_type__model="tmpsaldocontabilidadverificacion",
    )
    user.user_permissions.add(perm)


def _payload(**overrides):
    data = {
        "anio": 2024,
        "mes": 6,
        "corregir_saldos": True,
        "identificador": _identificador(),
    }
    data.update(overrides)
    return data


def _post(api_client, admin, **overrides):
    _grant_permiso_verificar(admin)
    api_client.force_authenticate(user=admin)
    return api_client.post(URL, _payload(**overrides), format="json")


def _crear_tercero() -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(
            descripcion="Tipo identificación verif saldo CT"
        )
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TV{uuid4().hex[:10]}",
        descripcion=f"Tercero verif {uuid4().hex[:6]}",
        activo=True,
    )


def _periodo_abierto(anio=2024, mes=6, *, estado=EstadoPeriodoChoices.ABIERTO):
    return PeriodoFactory(anio=anio, mes=mes, estado=estado)


def _cuenta_detalle(**kwargs):
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "activo": True,
        "requiere_nit": False,
        "requiere_centro_costo": False,
    }
    defaults.update(kwargs)
    if "cuenta_contable" not in defaults:
        defaults["cuenta_contable"] = f"11{uuid4().hex[:3]}"
    return PlanDeCuentasFactory(**defaults)


def _movimiento(
    anio, mes, cuenta, valor, dc, *, tercero=None, centro=None, anulado=False
):
    doc = DocumentoCtFactory(anio=anio, mes=mes, anulado=anulado)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        centro_costo=centro,
        valor_movimiento=Decimal(str(valor)),
        debito_credito=dc,
        numero_item=1,
    )


def _corromper_saldo(
    anio, mes, cuenta, *, tercero=None, centro=None, delta=Decimal("50")
):
    saldo = SaldoContable.objects.get(
        anio=anio,
        mes=mes,
        cuenta_contable=cuenta,
        tercero=tercero,
        centro_costo=centro,
    )
    saldo.total_debitos = saldo.total_debitos + delta
    saldo.save(update_fields=["total_debitos", "updated_at"])


def _saldo_final(anio, mes, cuenta, *, tercero=None, centro=None) -> Decimal:
    saldo = SaldoContable.objects.get(
        anio=anio,
        mes=mes,
        cuenta_contable=cuenta,
        tercero=tercero,
        centro_costo=centro,
    )
    return saldo.saldo_anterior + saldo.total_debitos - saldo.total_creditos


# --- Spec: casos de organización (1–3) ---


@pytest.mark.django_db
def test_verificacion_cuenta_sin_nit_ni_centro_organiza_saldo(api_client, admin):
    """Caso 1: cuenta sin nit ni centro — alterar saldo y organizar."""
    _periodo_abierto()
    cuenta = _cuenta_detalle()
    _movimiento(2024, 6, cuenta, 100, "D")
    esperado = _saldo_final(2024, 6, cuenta)
    _corromper_saldo(2024, 6, cuenta)

    response = _post(api_client, admin, cuenta_contable=cuenta.id)

    assert response.status_code == 200
    assert response.data["message"] == "Verificación realizada"
    assert _saldo_final(2024, 6, cuenta) == esperado


@pytest.mark.django_db
def test_verificacion_cuenta_requiere_nit_organiza_saldo(api_client, admin):
    """Caso 2: cuenta requiere nit — alterar saldo y organizar."""
    _periodo_abierto()
    tercero = _crear_tercero()
    cuenta = _cuenta_detalle(requiere_nit=True)
    _movimiento(2024, 6, cuenta, 200, "D", tercero=tercero)
    esperado = _saldo_final(2024, 6, cuenta, tercero=tercero)
    _corromper_saldo(2024, 6, cuenta, tercero=tercero)

    response = _post(api_client, admin, cuenta_contable=cuenta.id)

    assert response.status_code == 200
    assert _saldo_final(2024, 6, cuenta, tercero=tercero) == esperado


@pytest.mark.django_db
def test_verificacion_cuenta_requiere_nit_y_centro_organiza_saldo(api_client, admin):
    """Caso 3: cuenta requiere nit y centro — alterar saldo y organizar."""
    _periodo_abierto()
    tercero = _crear_tercero()
    centro = CentroDeCostoFactory(activo=True)
    cuenta = _cuenta_detalle(requiere_nit=True, requiere_centro_costo=True)
    _movimiento(2024, 6, cuenta, 300, "C", tercero=tercero, centro=centro)
    esperado = _saldo_final(2024, 6, cuenta, tercero=tercero, centro=centro)
    _corromper_saldo(2024, 6, cuenta, tercero=tercero, centro=centro)

    response = _post(api_client, admin, cuenta_contable=cuenta.id)

    assert response.status_code == 200
    assert _saldo_final(2024, 6, cuenta, tercero=tercero, centro=centro) == esperado


# --- Permisos y datos requeridos ---


@pytest.mark.django_db
def test_verificacion_sin_permiso_salcon_001(api_client, admin):
    _periodo_abierto()
    cuenta = _cuenta_detalle()
    api_client.force_authenticate(user=UserFactory())
    response = api_client.post(
        URL,
        _payload(cuenta_contable=cuenta.id, corregir_saldos=False),
        format="json",
    )
    assert response.status_code == 403
    assert _error_code(response) in ("SALCON_001", "PERMISSION_DENIED")


@pytest.mark.django_db
def test_servicio_sin_permiso_salcon_001(admin):
    _periodo_abierto()
    with pytest.raises(SaldoContablePermissionError) as exc:
        VerificacionSaldosContablesService.verificar(
            UserFactory(),
            _payload(corregir_saldos=False),
        )
    assert exc.value.detail["errors"][0]["code"] == "SALCON_001"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload_extra,field",
    [
        ({"anio": None}, "anio"),
        ({"mes": None}, "mes"),
        ({"corregir_saldos": None}, "corregir_saldos"),
        ({"identificador": None}, "identificador"),
        ({"identificador": ""}, "identificador"),
        ({"identificador": "abc"}, "identificador"),
        ({"identificador": "202401011200"}, "identificador"),
    ],
)
def test_verificacion_campos_requeridos_salcon_004(
    api_client, admin, payload_extra, field
):
    _periodo_abierto()
    payload = _payload(corregir_saldos=False)
    payload.update(payload_extra)
    _grant_permiso_verificar(admin)
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "SALCON_004"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload_extra",
    [
        {"anio": 1999},
        {"anio": 3000},
        {"mes": 0},
        {"mes": 14},
    ],
)
def test_verificacion_anio_mes_invalidos_salcon_004(api_client, admin, payload_extra):
    _periodo_abierto()
    response = _post(api_client, admin, corregir_saldos=False, **payload_extra)
    assert response.status_code == 400
    assert _error_code(response) == "SALCON_004"


# --- Período ---


@pytest.mark.django_db
def test_verificacion_periodo_no_existe_per_003(api_client, admin):
    cuenta = _cuenta_detalle()
    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
    )
    assert response.status_code == 404
    assert _error_code(response) == "PER_003"


@pytest.mark.django_db
def test_periodos_a_procesar_meses_siguientes_sin_filas_devuelve_periodo_solicitado():
    periodos = VerificacionSaldosContablesService._periodos_a_procesar(
        "default",
        2024,
        6,
        meses_siguientes=True,
    )
    assert periodos == [(2024, 6)]


@pytest.mark.django_db
def test_validar_periodos_periodo_inexistente_lanza_per_003():
    with pytest.raises(PeriodoNotFoundError) as exc:
        VerificacionSaldosContablesService._validar_periodos(
            "default",
            [(2024, 6)],
            anio=2024,
            mes=6,
        )
    assert exc.value.detail["errors"][0]["code"] == "PER_003"


@pytest.mark.django_db
def test_serializar_resultados_no_oculta_desfases_por_tercero(admin):
    cuenta = _cuenta_detalle(requiere_nit=True)
    tercero_a = _crear_tercero()
    tercero_b = _crear_tercero()
    identificador = _identificador()

    for tercero, debitos_sistema, debitos_calculado in (
        (tercero_a, Decimal("100"), Decimal("150")),
        (tercero_b, Decimal("100"), Decimal("50")),
    ):
        TmpSaldoContabilidadVerificacion.objects.create(
            usuario=admin,
            identificador=identificador,
            anio=2024,
            mes=6,
            cuenta_contable=cuenta,
            tercero=tercero,
            saldo_anterior_sistema=Decimal("0"),
            total_debitos_sistema=debitos_sistema,
            total_creditos_sistema=Decimal("0"),
            saldo_anterior_calculado=Decimal("0"),
            total_debitos_calculado=debitos_calculado,
            total_creditos_calculado=Decimal("0"),
        )

    data = VerificacionSaldosContablesService._serializar_resultados(
        db_alias="default",
        identificador=identificador,
        user_id=admin.id,
    )

    assert len(data) == 2
    ajustes = {row["tercero"]: row["saldo_ajuste"] for row in data}
    assert ajustes[tercero_a.id] == "50.000000"
    assert ajustes[tercero_b.id] == "-50.000000"


@pytest.mark.django_db
def test_verificacion_anio_invalido_reporta_campo_anio(api_client, admin):
    _periodo_abierto()
    response = _post(
        api_client,
        admin,
        anio="abc",
        mes=6,
        corregir_saldos=False,
    )
    assert response.status_code == 400
    assert _error_code(response) == "SALCON_004"
    assert response.data["errors"][0]["field"] == "anio"


@pytest.mark.django_db
def test_verificacion_periodo_cerrado_per_007(api_client, admin):
    _periodo_abierto(estado=EstadoPeriodoChoices.CERRADO)
    cuenta = _cuenta_detalle()
    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
    )
    assert response.status_code == 400
    assert _error_code(response) == "PER_007"


@pytest.mark.django_db
def test_verificacion_meses_siguientes_periodo_posterior_cerrado_per_007(
    api_client, admin
):
    _periodo_abierto(mes=6)
    _periodo_abierto(mes=7, estado=EstadoPeriodoChoices.CERRADO)
    cuenta = _cuenta_detalle()
    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
        meses_siguientes=True,
    )
    assert response.status_code == 400
    assert _error_code(response) == "PER_007"


# --- Cuenta contable opcional ---


@pytest.mark.django_db
def test_verificacion_cuenta_inexistente_puc_003(api_client, admin):
    _periodo_abierto()
    response = _post(
        api_client,
        admin,
        cuenta_contable=999999,
        corregir_saldos=False,
    )
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_verificacion_cuenta_inactiva_puc_007(api_client, admin):
    _periodo_abierto()
    cuenta = _cuenta_detalle(activo=False)
    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_verificacion_cuenta_mayor_puc_020(api_client, admin):
    _periodo_abierto()
    cuenta = PlanDeCuentasFactory(
        cuenta_contable=f"1{uuid4().hex[:2]}",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_020"


# --- Modos verificar vs organizar ---


@pytest.mark.django_db
def test_solo_verificar_no_corrige_saldo_pero_reporta_ajuste(api_client, admin):
    _periodo_abierto()
    cuenta = _cuenta_detalle()
    _movimiento(2024, 6, cuenta, 100, "D")
    esperado = _saldo_final(2024, 6, cuenta)
    _corromper_saldo(2024, 6, cuenta)
    corrupto = _saldo_final(2024, 6, cuenta)
    assert corrupto != esperado

    identificador = _identificador()
    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
        identificador=identificador,
    )

    assert response.status_code == 200
    assert _saldo_final(2024, 6, cuenta) == corrupto
    assert len(response.data["data"]) == 1
    fila = response.data["data"][0]
    assert fila["cuenta"] == cuenta.id
    assert fila["cuenta_cod"] == cuenta.cuenta_contable
    assert fila["cuenta_desc"] == cuenta.descripcion
    assert fila["saldo_ajuste"] != "0.000000"
    assert TmpSaldoContabilidadVerificacion.objects.filter(
        identificador=identificador
    ).exists()


@pytest.mark.django_db
def test_sin_diferencias_respuesta_data_vacia(api_client, admin):
    _periodo_abierto()
    cuenta = _cuenta_detalle()
    _movimiento(2024, 6, cuenta, 75, "D")

    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
    )

    assert response.status_code == 200
    assert response.data["data"] == []
    assert response.data["message"] == "Sin saldos desfasados"


@pytest.mark.django_db
def test_segunda_verificacion_post_organizar_sin_diferencias(api_client, admin):
    _periodo_abierto()
    cuenta_a = _cuenta_detalle(cuenta_contable="11050501")
    cuenta_b = _cuenta_detalle(cuenta_contable="112520")
    _movimiento(2024, 6, cuenta_a, 100, "D")
    _movimiento(2024, 6, cuenta_b, 50, "C")
    _corromper_saldo(2024, 6, cuenta_a)
    _corromper_saldo(2024, 6, cuenta_b, delta=Decimal("2"))

    primera = _post(
        api_client,
        admin,
        anio=2024,
        mes=6,
        corregir_saldos=False,
    )
    assert primera.status_code == 200
    assert len(primera.data["data"]) == 2

    organizar = _post(
        api_client,
        admin,
        anio=2024,
        mes=6,
        corregir_saldos=True,
    )
    assert organizar.status_code == 200
    assert len(organizar.data["data"]) == 2

    segunda = _post(
        api_client,
        admin,
        anio=2024,
        mes=6,
        corregir_saldos=False,
    )
    assert segunda.status_code == 200
    assert segunda.data["data"] == []
    assert segunda.data["message"] == "Sin saldos desfasados"


@pytest.mark.django_db
def test_verificacion_normaliza_tercero_y_centro_segun_puc(api_client, admin):
    _periodo_abierto(anio=2026, mes=6)
    tercero = _crear_tercero()
    centro = CentroDeCostoFactory()

    cuenta_sin_dim = _cuenta_detalle(
        requiere_nit=False,
        requiere_centro_costo=False,
        cuenta_contable=f"11{uuid4().hex[:6]}",
    )
    _movimiento(2026, 6, cuenta_sin_dim, 50, "D", tercero=tercero, centro=centro)
    _movimiento(2026, 6, cuenta_sin_dim, 100, "D")
    _corromper_saldo(2026, 6, cuenta_sin_dim)

    cuenta_requiere_nit = _cuenta_detalle(
        requiere_nit=True,
        requiere_centro_costo=False,
        cuenta_contable=f"12{uuid4().hex[:6]}",
    )
    _movimiento(2026, 6, cuenta_requiere_nit, 2, "D", tercero=tercero, centro=centro)
    _corromper_saldo(2026, 6, cuenta_requiere_nit, tercero=tercero, centro=centro)

    primera = _post(api_client, admin, anio=2026, mes=6, corregir_saldos=False)
    assert primera.status_code == 200
    assert len(primera.data["data"]) >= 1

    organizar = _post(api_client, admin, anio=2026, mes=6, corregir_saldos=True)
    assert organizar.status_code == 200

    segunda = _post(api_client, admin, anio=2026, mes=6, corregir_saldos=False)
    assert segunda.status_code == 200
    assert segunda.data["data"] == []
    assert segunda.data["message"] == "Sin saldos desfasados"


@pytest.mark.django_db
def test_verificacion_sin_filtro_cuenta_procesa_todas_las_cuentas_con_movimiento(
    api_client, admin
):
    _periodo_abierto()
    cuenta_a = _cuenta_detalle(cuenta_contable=f"11{uuid4().hex[:2]}")
    cuenta_b = _cuenta_detalle(cuenta_contable=f"12{uuid4().hex[:2]}")
    _movimiento(2024, 6, cuenta_a, 100, "D")
    _movimiento(2024, 6, cuenta_b, 50, "C")
    _corromper_saldo(2024, 6, cuenta_a)
    _corromper_saldo(2024, 6, cuenta_b, delta=Decimal("10"))

    response = _post(api_client, admin, corregir_saldos=True)

    assert response.status_code == 200
    assert _saldo_final(2024, 6, cuenta_a) == Decimal("100")
    assert _saldo_final(2024, 6, cuenta_b) == Decimal("-50")


# --- Limpieza de saldos inválidos (solo al organizar) ---


@pytest.mark.django_db
def test_solo_verificar_no_elimina_saldos_cuenta_mayor(api_client, admin):
    _periodo_abierto()
    cuenta_mayor = PlanDeCuentasFactory(
        cuenta_contable=f"1{uuid4().hex[:2]}",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    SaldoContableFactory(anio=2024, mes=6, cuenta_contable=cuenta_mayor)

    response = _post(api_client, admin, corregir_saldos=False)

    assert response.status_code == 200
    assert SaldoContable.objects.filter(
        anio=2024, mes=6, cuenta_contable=cuenta_mayor
    ).exists()


@pytest.mark.django_db
def test_organizar_elimina_saldos_cuenta_mayor(api_client, admin):
    _periodo_abierto()
    cuenta_mayor = PlanDeCuentasFactory(
        cuenta_contable=f"1{uuid4().hex[:2]}",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        activo=True,
    )
    SaldoContableFactory(anio=2024, mes=6, cuenta_contable=cuenta_mayor)

    response = _post(api_client, admin, corregir_saldos=True)

    assert response.status_code == 200
    assert not SaldoContable.objects.filter(
        anio=2024, mes=6, cuenta_contable=cuenta_mayor
    ).exists()


@pytest.mark.django_db
def test_solo_verificar_no_elimina_saldo_con_tercero_cuando_cuenta_no_requiere_nit(
    api_client, admin
):
    _periodo_abierto()
    tercero = _crear_tercero()
    cuenta = _cuenta_detalle(requiere_nit=False)
    SaldoContableFactory(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        tercero=tercero,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("10"),
        total_creditos=Decimal("0"),
    )

    response = _post(
        api_client, admin, cuenta_contable=cuenta.id, corregir_saldos=False
    )

    assert response.status_code == 200
    assert SaldoContable.objects.filter(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        tercero=tercero,
    ).exists()


@pytest.mark.django_db
def test_organizar_elimina_saldo_con_tercero_cuando_cuenta_no_requiere_nit(
    api_client, admin
):
    _periodo_abierto()
    tercero = _crear_tercero()
    cuenta = _cuenta_detalle(requiere_nit=False)
    SaldoContableFactory(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        tercero=tercero,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("10"),
        total_creditos=Decimal("0"),
    )

    response = _post(api_client, admin, cuenta_contable=cuenta.id, corregir_saldos=True)

    assert response.status_code == 200
    assert not SaldoContable.objects.filter(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        tercero=tercero,
    ).exists()


@pytest.mark.django_db
def test_solo_verificar_no_elimina_saldo_con_centro_cuando_cuenta_no_requiere_centro(
    api_client, admin
):
    _periodo_abierto()
    centro = CentroDeCostoFactory(activo=True)
    cuenta = _cuenta_detalle(requiere_centro_costo=False)
    SaldoContableFactory(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        centro_costo=centro,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("5"),
        total_creditos=Decimal("0"),
    )

    response = _post(
        api_client, admin, cuenta_contable=cuenta.id, corregir_saldos=False
    )

    assert response.status_code == 200
    assert SaldoContable.objects.filter(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        centro_costo=centro,
    ).exists()


@pytest.mark.django_db
def test_organizar_elimina_saldo_con_centro_cuando_cuenta_no_requiere_centro(
    api_client, admin
):
    _periodo_abierto()
    centro = CentroDeCostoFactory(activo=True)
    cuenta = _cuenta_detalle(requiere_centro_costo=False)
    SaldoContableFactory(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        centro_costo=centro,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("5"),
        total_creditos=Decimal("0"),
    )

    response = _post(api_client, admin, cuenta_contable=cuenta.id, corregir_saldos=True)

    assert response.status_code == 200
    assert not SaldoContable.objects.filter(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        centro_costo=centro,
    ).exists()


# --- Meses siguientes y documentos anulados ---


@pytest.mark.django_db
def test_meses_siguientes_organiza_periodos_posteriores(api_client, admin):
    _periodo_abierto(mes=6)
    _periodo_abierto(mes=7)
    cuenta = _cuenta_detalle()
    _movimiento(2024, 6, cuenta, 100, "D")
    _movimiento(2024, 7, cuenta, 40, "D")
    esperado_7 = _saldo_final(2024, 7, cuenta)
    _corromper_saldo(2024, 7, cuenta)

    response = _post(
        api_client,
        admin,
        mes=6,
        cuenta_contable=cuenta.id,
        meses_siguientes=True,
        corregir_saldos=True,
    )

    assert response.status_code == 200
    assert _saldo_final(2024, 7, cuenta) == esperado_7


@pytest.mark.django_db
def test_documento_anulado_no_incluye_movimiento_en_calculo(api_client, admin):
    _periodo_abierto()
    cuenta = _cuenta_detalle()
    _movimiento(2024, 6, cuenta, 100, "D")
    _movimiento(2024, 6, cuenta, 999, "D", anulado=True)
    saldo = SaldoContable.objects.get(anio=2024, mes=6, cuenta_contable=cuenta)
    saldo.total_debitos = Decimal("200")
    saldo.save(update_fields=["total_debitos", "updated_at"])

    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=True,
    )

    assert response.status_code == 200
    assert _saldo_final(2024, 6, cuenta) == Decimal("100")


# --- Tmp y limpieza ---


@pytest.mark.django_db
def test_registra_resultado_en_tmp_saldo_contabilidad_verificacion(api_client, admin):
    _periodo_abierto()
    cuenta = _cuenta_detalle()
    _movimiento(2024, 6, cuenta, 80, "D")
    _corromper_saldo(2024, 6, cuenta)
    identificador = _identificador()

    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
        identificador=identificador,
    )

    assert response.status_code == 200
    tmp = TmpSaldoContabilidadVerificacion.objects.get(identificador=identificador)
    assert tmp.cuenta_contable_id == cuenta.id
    assert tmp.anio == 2024
    assert tmp.mes == 6


@pytest.mark.django_db
def test_limpieza_tmp_elimina_registros_mayores_a_siete_dias(api_client, admin):
    from datetime import timedelta

    from django.utils import timezone

    _periodo_abierto()
    cuenta = _cuenta_detalle()
    _movimiento(2024, 6, cuenta, 60, "D")
    _corromper_saldo(2024, 6, cuenta)

    identificador_viejo = "20200101120000"
    registro_viejo = TmpSaldoContabilidadVerificacion.objects.create(
        usuario=admin,
        identificador=identificador_viejo,
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        saldo_anterior_sistema=Decimal("0"),
        total_debitos_sistema=Decimal("0"),
        total_creditos_sistema=Decimal("0"),
        saldo_anterior_calculado=Decimal("0"),
        total_debitos_calculado=Decimal("0"),
        total_creditos_calculado=Decimal("0"),
    )
    TmpSaldoContabilidadVerificacion.objects.filter(pk=registro_viejo.pk).update(
        created_at=timezone.now() - timedelta(days=8)
    )

    response = _post(
        api_client,
        admin,
        cuenta_contable=cuenta.id,
        corregir_saldos=False,
    )

    assert response.status_code == 200
    assert not TmpSaldoContabilidadVerificacion.objects.filter(
        identificador=identificador_viejo
    ).exists()
