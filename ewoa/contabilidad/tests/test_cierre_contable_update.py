from uuid import uuid4

import pytest

from ewoa.audit.models import LogEntry
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.contabilidad.errors import CierreContablePermissionError
from ewoa.contabilidad.models.cierre_contable import (
    CierreContable,
    CierreContableCuentaCerrar,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.services.cierre_contable_service import CierreContableService
from ewoa.contabilidad.tests.cierre_contable_helpers import (
    obtener_o_crear_tipo_comprobante_cierre,
)
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)
from ewoa.core.tests.factories import CentroDeCostoFactory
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


def _crear_tercero(
    *, activo: bool = True, descripcion: str = "Tercero prueba cierre"
) -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(
            descripcion="Tipo identificación cierre"
        )
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TCI{uuid4().hex[:12]}",
        descripcion=descripcion,
        activo=activo,
    )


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
    payload = _payload(
        descripcion=overrides.pop("descripcion", "Cierre original"),
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=overrides.pop(
            "cuentas_contables_cerrar",
            [cuenta_a.id],
        ),
        **overrides,
    )
    cierre = CierreContableService.adicionar(
        user=admin,
        payload=payload,
        validar_permiso=False,
    )
    return cierre, cuenta_cierre, cuenta_a


@pytest.mark.django_db
@pytest.mark.auditlog
def test_update_ok_todos_los_campos(api_client, admin):
    """Caso 1: modificación exitosa con todos los campos válidos."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    cuenta_b = PlanDeCuentasFactory(
        cuenta_contable="4205",
        descripcion="Cuenta B",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    nueva_cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable="5910",
        descripcion="Nueva cuenta cierre",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    tercero = _crear_tercero(descripcion="Cliente modificado")
    centro = CentroDeCostoFactory(descripcion="Centro modificado", activo=True)
    tipo = TipoComprobanteFactory(
        codigo="MOD",
        descripcion="Cierre modificado",
        clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
        activo=True,
    )
    before_log = LogEntry.objects.get_for_model(CierreContable).count()

    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            descripcion="Cierre actualizado completo",
            cuenta_contable_cierre=nueva_cuenta_cierre.id,
            tercero_cierre=tercero.id,
            centro_costo_cierre=centro.id,
            tipo_comprobante_cierre=tipo.id,
            activo=True,
            cuentas_contables_cerrar=[cuenta_a.id, cuenta_b.id],
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["message"] == "Cierre contable actualizado exitosamente"
    data = response.data["data"]
    assert data["descripcion"] == "Cierre actualizado completo"
    assert data["cuenta_contable_cierre"] == nueva_cuenta_cierre.id
    assert data["tercero_cierre"] == tercero.id
    assert data["centro_costo_cierre"] == centro.id
    assert data["tipo_comprobante_cierre"] == tipo.id
    assert len(data["cuentas_contables_cerrar"]) == 2
    after_log = LogEntry.objects.get_for_model(CierreContable).count()
    assert after_log > before_log


@pytest.mark.django_db
def test_update_preserva_activo_si_no_se_envia(api_client, admin):
    """Caso 2: preservación del estado activo cuando se omite en el request."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    cierre.activo = False
    cierre.save(update_fields=["activo", "updated_at"])

    payload = _payload(
        descripcion="Cierre sin cambiar activo",
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=[cuenta_a.id],
    )
    assert "activo" not in payload

    response = api_client.put(f"{URL}{cierre.id}/", payload, format="json")

    assert response.status_code == 200
    assert response.data["data"]["activo"] is False
    cierre.refresh_from_db()
    assert cierre.activo is False


@pytest.mark.django_db
def test_update_misma_descripcion_ok(api_client, admin):
    """Caso 3: modificación exitosa manteniendo la misma descripción actual."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(
        admin,
        descripcion="Cierre sin cambio descripcion",
    )
    cuenta_nueva = PlanDeCuentasFactory(
        cuenta_contable="4305",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            descripcion="Cierre sin cambio descripcion",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_nueva.id],
        ),
        format="json",
    )

    assert response.status_code == 200
    assert response.data["data"]["descripcion"] == "Cierre sin cambio descripcion"
    assert (
        response.data["data"]["cuentas_contables_cerrar"][0]["cuenta_contable_cerrar"]
        == cuenta_nueva.id
    )


@pytest.mark.parametrize(
    "campo,valor",
    [
        ("descripcion", None),
        ("cuenta_contable_cierre", None),
        ("cuentas_contables_cerrar", None),
        ("cuentas_contables_cerrar", []),
    ],
)
@pytest.mark.django_db
def test_update_rechaza_campos_obligatorios(api_client, admin, campo, valor):
    """Caso 4: validación de campos obligatorios vacíos."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    payload = _payload(
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=[cuenta_a.id],
    )
    if valor is None:
        payload.pop(campo, None)
    else:
        payload[campo] = valor

    response = api_client.put(f"{URL}{cierre.id}/", payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "CIECON_004"


@pytest.mark.django_db
def test_update_sin_permiso_servicio(admin):
    """Caso 5: control de permisos para modificación."""
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    user = UserFactory()
    with pytest.raises(CierreContablePermissionError) as exc:
        CierreContableService.modificar(
            user=user,
            registro_id=cierre.id,
            payload=_payload(
                cuenta_contable_cierre=cuenta_cierre.id,
                cuentas_contables_cerrar=[cuenta_a.id],
            ),
        )
    assert exc.value.detail["errors"][0]["code"] == "CIECON_001"


@pytest.mark.django_db
def test_update_sin_permiso_api(api_client, admin):
    api_client.force_authenticate(user=UserFactory())
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            descripcion="Sin permiso",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"


@pytest.mark.django_db
def test_update_descripcion_mayor_250(api_client, admin):
    """Caso 6: validación de longitud máxima de la descripción modificada."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            descripcion="X" * 251,
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CIECON_006"


@pytest.mark.django_db
def test_update_descripcion_duplicada(api_client, admin):
    """Caso 7: conflicto por descripción duplicada con otro registro."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    otro, _, _ = _crear_cierre_via_servicio(admin, descripcion="Otro cierre existente")

    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            descripcion="Otro cierre existente",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CIECON_002"
    assert otro.descripcion == "Otro cierre existente"


@pytest.mark.django_db
def test_update_tercero_inexistente(api_client, admin):
    """Caso 8: tercero no existe."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tercero_cierre=999999,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "TER_003"


@pytest.mark.django_db
def test_update_tercero_inactivo(api_client, admin):
    """Caso 8: tercero inactivo."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    tercero = _crear_tercero(activo=False)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tercero_cierre=tercero.id,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "TER_007"


@pytest.mark.django_db
def test_update_centro_costo_inexistente(api_client, admin):
    """Caso 9: centro de costo no existe."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            centro_costo_cierre=999999,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "CENCOS_003"


@pytest.mark.django_db
def test_update_centro_costo_inactivo(api_client, admin):
    """Caso 9: centro de costo inactivo."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    centro = CentroDeCostoFactory(activo=False)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            centro_costo_cierre=centro.id,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CENCOS_007"


@pytest.mark.django_db
def test_update_tipo_comprobante_inexistente(api_client, admin):
    """Caso 10: tipo de comprobante no existe."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tipo_comprobante_cierre=999999,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "TIPCOMP_003"


@pytest.mark.django_db
def test_update_tipo_comprobante_inactivo(api_client, admin):
    """Caso 10: tipo de comprobante inactivo."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    tipo = TipoComprobanteFactory(activo=False)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tipo_comprobante_cierre=tipo.id,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "TIPCOMP_007"


@pytest.mark.django_db
def test_update_cuenta_cerrar_inexistente(api_client, admin):
    """Caso 11: cuenta contable a cerrar no existe."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, _ = _crear_cierre_via_servicio(admin)
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[999999],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"
    assert CierreContableCuentaCerrar.objects.filter(cierre_contable=cierre).exists()


@pytest.mark.django_db
def test_update_cuenta_cerrar_inactiva(api_client, admin):
    """Caso 11: cuenta contable a cerrar inactiva."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    cuenta_inactiva = PlanDeCuentasFactory(
        cuenta_contable="4999",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
    )
    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_inactiva.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"
    assert CierreContableCuentaCerrar.objects.filter(
        cierre_contable=cierre,
        cuenta_contable_cerrar=cuenta_a,
    ).exists()


@pytest.mark.django_db
def test_update_omite_cuentas_dependientes_redundantes(api_client, admin):
    """Caso 12: exclusión de cuentas dependientes/redundantes en la modificación."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, _ = _crear_cierre_via_servicio(admin)
    mayor = PlanDeCuentasFactory(
        cuenta_contable="51",
        descripcion="Gastos operacionales",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
        activo=True,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="5105",
        descripcion="Gasto personal",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=mayor,
        activo=True,
    )

    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            descripcion="Cierre con jerarquía",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[mayor.id, detalle.id],
        ),
        format="json",
    )

    assert response.status_code == 200
    assert len(response.data["data"]["cuentas_contables_cerrar"]) == 1
    assert (
        response.data["data"]["cuentas_contables_cerrar"][0][
            "cuenta_contable_cerrar_cuenta"
        ]
        == "51"
    )


@pytest.mark.django_db
def test_update_sincroniza_cuentas_asociadas(api_client, admin):
    """Caso 13: reemplazo correcto de cuentas asociadas."""
    api_client.force_authenticate(user=admin)
    cierre, cuenta_cierre, cuenta_a = _crear_cierre_via_servicio(admin)
    cuenta_b = PlanDeCuentasFactory(
        cuenta_contable="4405",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_c = PlanDeCuentasFactory(
        cuenta_contable="4505",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.put(
        f"{URL}{cierre.id}/",
        _payload(
            descripcion="Cierre sincronizado",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_b.id, cuenta_c.id],
        ),
        format="json",
    )

    assert response.status_code == 200
    ids = {
        item.cuenta_contable_cerrar_id
        for item in CierreContableCuentaCerrar.objects.filter(cierre_contable=cierre)
    }
    assert ids == {cuenta_b.id, cuenta_c.id}
    assert cuenta_a.id not in ids


@pytest.mark.django_db
def test_update_cierre_no_existente(api_client, admin):
    """Caso 14: cierre contable no existente."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_a = _cuentas_base_simple()
    response = api_client.put(
        f"{URL}999999/",
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_a.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "CIECON_003"


def _cuentas_base_simple():
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable="5906",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_a = PlanDeCuentasFactory(
        cuenta_contable="4136",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    return cuenta_cierre, cuenta_a
