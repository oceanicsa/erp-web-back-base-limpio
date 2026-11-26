from uuid import uuid4

import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import CierreContablePermissionError
from ewoa.contabilidad.models.cierre_contable import (
    CierreContable,
    CierreContableCuentaCerrar,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.cierre_contable_service import CierreContableService
from ewoa.contabilidad.tests.cierre_contable_helpers import (
    obtener_o_crear_tipo_comprobante_cierre,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cierre-contable-definir/"


def _payload(**overrides):
    cuenta_cierre = overrides.pop("cuenta_contable_cierre", None)
    cuentas_cerrar = overrides.pop("cuentas_contables_cerrar", None)
    data = {
        "descripcion": "Cierre ingresos y gastos",
        "cuenta_contable_cierre": cuenta_cierre,
        "cuentas_contables_cerrar": cuentas_cerrar,
    }
    data.update(overrides)
    if data.get("tipo_comprobante_cierre") in (None, ""):
        data["tipo_comprobante_cierre"] = obtener_o_crear_tipo_comprobante_cierre().id
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


def _crear_cierre_via_servicio(admin, **overrides):
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable=f"59{uuid4().hex[:8]}",
        descripcion="Cuenta cierre base",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_a = PlanDeCuentasFactory(
        cuenta_contable=f"41{uuid4().hex[:8]}",
        descripcion="Cuenta A",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_b = PlanDeCuentasFactory(
        cuenta_contable=f"42{uuid4().hex[:8]}",
        descripcion="Cuenta B",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    payload = _payload(
        descripcion=overrides.pop("descripcion", "Cierre original"),
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=overrides.pop(
            "cuentas_contables_cerrar",
            [cuenta_a.id, cuenta_b.id],
        ),
        tipo_comprobante_cierre=obtener_o_crear_tipo_comprobante_cierre().id,
        **overrides,
    )
    cierre = CierreContableService.adicionar(
        user=admin,
        payload=payload,
        validar_permiso=False,
    )
    return cierre, cuenta_a, cuenta_b


@pytest.mark.django_db
def test_delete_ok_activo(api_client, admin):
    """Caso 1: eliminación exitosa de un cierre contable activo."""
    api_client.force_authenticate(user=admin)
    cierre, _, _ = _crear_cierre_via_servicio(admin, descripcion="Cierre activo")
    cierre_id = cierre.id
    detalle_ids = list(
        CierreContableCuentaCerrar.objects.filter(
            cierre_contable_id=cierre_id
        ).values_list("id", flat=True)
    )

    response = api_client.delete(f"{URL}{cierre_id}/")

    assert response.status_code == 200
    assert response.data["message"] == "Cierre contable eliminado exitosamente"
    assert response.data["data"]["id"] == cierre_id
    assert response.data["data"]["activo"] is True
    assert not CierreContable.objects.filter(pk=cierre_id).exists()
    assert not CierreContableCuentaCerrar.objects.filter(id__in=detalle_ids).exists()


@pytest.mark.django_db
def test_delete_con_generacion_completada_ciecon_008(api_client, admin):
    from decimal import Decimal

    from ewoa.common.models.periodo import EstadoPeriodoChoices
    from ewoa.common.tests.factories import PeriodoFactory
    from ewoa.contabilidad.models.cierre_contable_generacion import (
        CierreContableGeneracionEstado,
    )
    from ewoa.contabilidad.tests.factories import SaldoContableFactory
    from ewoa.contabilidad.tests.test_cierre_contable_generacion import (
        _crear_cierre,
        _preparar_periodos_y_consecutivo,
    )

    api_client.force_authenticate(user=admin)
    cierre, _, cuenta_cerrar, tipo = _crear_cierre(admin)
    _preparar_periodos_y_consecutivo(admin, tipo)
    SaldoContableFactory(
        anio=2024,
        mes=13,
        cuenta_contable=cuenta_cerrar,
        saldo_anterior=Decimal("0"),
        total_debitos=Decimal("10"),
        total_creditos=Decimal("0"),
    )
    gen = api_client.post(
        f"/api/contabilidad/cierre-contable/{cierre.id}/generacion/",
        {"anio": 2024, "cierre_contable": cierre.id},
        format="json",
    )
    assert gen.status_code == 202
    assert gen.data["data"]["estado"] == CierreContableGeneracionEstado.COMPLETADO

    response = api_client.delete(f"{URL}{cierre.id}/")

    assert response.status_code == 400
    assert _error_code(response) == "CIECON_008"
    assert CierreContable.objects.filter(pk=cierre.id).exists()


@pytest.mark.django_db
def test_delete_ok_inactivo(api_client, admin):
    """Caso 2: eliminación exitosa de un cierre contable inactivo."""
    api_client.force_authenticate(user=admin)
    cierre, _, _ = _crear_cierre_via_servicio(admin, descripcion="Cierre inactivo")
    cierre.activo = False
    cierre.save(update_fields=["activo", "updated_at"])

    response = api_client.delete(f"{URL}{cierre.id}/")

    assert response.status_code == 200
    assert response.data["data"]["activo"] is False
    assert not CierreContable.objects.filter(pk=cierre.id).exists()


@pytest.mark.django_db
def test_delete_no_existente(api_client, admin):
    """Caso 3: cierre contable inexistente."""
    api_client.force_authenticate(user=admin)
    response = api_client.delete(f"{URL}999999/")
    assert response.status_code == 404
    assert _error_code(response) == "CIECON_003"


@pytest.mark.django_db
def test_delete_sin_permiso_servicio(admin):
    """Caso 4: control de permisos para la eliminación."""
    cierre, _, _ = _crear_cierre_via_servicio(admin)
    user = UserFactory()
    with pytest.raises(CierreContablePermissionError) as exc:
        CierreContableService.eliminar(user=user, registro_id=cierre.id)
    assert exc.value.detail["errors"][0]["code"] == "CIECON_001"


@pytest.mark.django_db
def test_delete_sin_permiso_api(api_client, admin):
    api_client.force_authenticate(user=UserFactory())
    cierre, _, _ = _crear_cierre_via_servicio(admin)
    response = api_client.delete(f"{URL}{cierre.id}/")
    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"
    assert CierreContable.objects.filter(pk=cierre.id).exists()


@pytest.mark.django_db
def test_delete_elimina_cuentas_asociadas_en_cascada(api_client, admin):
    """Caso 5: verificación de eliminación en cascada de cuentas asociadas."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_a, cuenta_b = _crear_cierre_via_servicio(admin)
    assert (
        CierreContableCuentaCerrar.objects.filter(cierre_contable=cierre).count() == 2
    )

    response = api_client.delete(f"{URL}{cierre.id}/")

    assert response.status_code == 200
    assert not CierreContableCuentaCerrar.objects.filter(
        cierre_contable_id=cierre.id
    ).exists()
    assert not CierreContableCuentaCerrar.objects.filter(
        cuenta_contable_cerrar_id__in=[cuenta_a.id, cuenta_b.id],
        cierre_contable_id=cierre.id,
    ).exists()


@pytest.mark.django_db
@pytest.mark.auditlog
def test_delete_genera_log_auditoria(api_client, admin):
    """Caso 6: registro obligatorio en el log de auditoría."""
    api_client.force_authenticate(user=admin)
    cierre, _, _ = _crear_cierre_via_servicio(admin)
    before = LogEntry.objects.get_for_model(CierreContable).count()

    response = api_client.delete(f"{URL}{cierre.id}/")

    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(CierreContable).count()
    assert after == before + 1


@pytest.mark.django_db
def test_delete_all_elimina_todos_los_cierres_contables(api_client, admin):
    api_client.force_authenticate(user=admin)
    _crear_cierre_via_servicio(admin, descripcion="Cierre ingresos")
    _crear_cierre_via_servicio(admin, descripcion="Cierre gastos")

    response = api_client.post(f"{URL}delete-all/")

    assert response.status_code == 200
    assert response.data["message"] == "Cierres contables eliminados exitosamente"
    assert response.data["data"]["eliminados"] == 2
    assert response.data["data"]["no_eliminados"] == 0
    assert CierreContable._default_manager.count() == 0
    assert CierreContableCuentaCerrar._default_manager.count() == 0


@pytest.mark.django_db
def test_delete_all_sin_cierres_contables_retorna_cero(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.post(f"{URL}delete-all/")

    assert response.status_code == 200
    assert response.data["message"] == "Cierres contables eliminados exitosamente"
    assert response.data["data"]["eliminados"] == 0
    assert response.data["data"]["no_eliminados"] == 0


@pytest.mark.django_db
def test_delete_all_sin_permiso_api(api_client, admin):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    _crear_cierre_via_servicio(admin)

    response = api_client.post(f"{URL}delete-all/")

    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"
    assert CierreContable._default_manager.count() == 1
