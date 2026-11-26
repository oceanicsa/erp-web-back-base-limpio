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


def _cuentas_base():
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable="5905",
        descripcion="Utilidad del ejercicio",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_cerrar = PlanDeCuentasFactory(
        cuenta_contable="4135",
        descripcion="Comercio al por mayor",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    return cuenta_cierre, cuenta_cerrar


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


@pytest.mark.django_db
def test_create_rechaza_cuenta_cierre_igual_a_cerrar(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="4135",
        descripcion="Ingresos",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta.id,
            cuentas_contables_cerrar=[cuenta.id],
        ),
        format="json",
    )

    assert response.status_code == 400
    assert _error_code(response) == "CIECON_009"


@pytest.mark.django_db
def test_create_ok_datos_minimos(api_client, admin):
    """Caso 1: adición exitosa con datos mínimos requeridos."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    before = CierreContable.objects.count()
    before_det = CierreContableCuentaCerrar.objects.count()

    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )

    assert response.status_code == 201
    assert response.data["message"] == "Cierre contable registrado exitosamente"
    data = response.data["data"]
    assert data["descripcion"] == "Cierre ingresos y gastos"
    assert data["cuenta_contable_cierre"] == cuenta_cierre.id
    assert data["cuenta_contable_cierre_cuenta"] == "5905"
    assert data["activo"] is True
    assert len(data["cuentas_contables_cerrar"]) == 1
    assert (
        data["cuentas_contables_cerrar"][0]["cuenta_contable_cerrar"]
        == cuenta_cerrar.id
    )
    assert CierreContable.objects.count() == before + 1
    assert CierreContableCuentaCerrar.objects.count() == before_det + 1


@pytest.mark.django_db
@pytest.mark.auditlog
def test_create_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    before = LogEntry.objects.get_for_model(CierreContable).count()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 201
    after = LogEntry.objects.get_for_model(CierreContable).count()
    assert after == before + 1


@pytest.mark.django_db
def test_create_ok_con_campos_opcionales(api_client, admin):
    """Caso 2: adición exitosa con todos los campos opcionales válidos."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    tercero = _crear_tercero(descripcion="Cliente cierre", activo=True)
    centro = CentroDeCostoFactory(descripcion="Centro principal", activo=True)
    tipo = TipoComprobanteFactory(
        codigo="CIE",
        descripcion="Cierre anual",
        clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
        activo=True,
    )

    response = api_client.post(
        URL,
        _payload(
            descripcion="Cierre completo",
            cuenta_contable_cierre=cuenta_cierre.id,
            tercero_cierre=tercero.id,
            centro_costo_cierre=centro.id,
            tipo_comprobante_cierre=tipo.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )

    assert response.status_code == 201
    data = response.data["data"]
    assert data["tercero_cierre"] == tercero.id
    assert data["tercero_cierre_desc"] == "Cliente cierre"
    assert data["centro_costo_cierre"] == centro.id
    assert data["centro_costo_cierre_desc"] == "Centro principal"
    assert data["tipo_comprobante_cierre"] == tipo.id
    assert data["tipo_comprobante_cierre_cod"] == "CIE"
    assert data["tipo_comprobante_cierre_desc"] == "Cierre anual"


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
def test_create_rechaza_campos_obligatorios(api_client, admin, campo, valor):
    """Caso 3: validación de campos obligatorios faltantes."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    payload = _payload(
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=[cuenta_cerrar.id],
    )
    if valor is None:
        payload.pop(campo, None)
    else:
        payload[campo] = valor

    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert _error_code(response) == "CIECON_004"


@pytest.mark.django_db
def test_create_rechaza_descripcion_vacia(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            descripcion="   ",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CIECON_004"


@pytest.mark.django_db
def test_create_sin_permiso_servicio():
    """Caso 4: control de permisos de usuario."""
    user = UserFactory()
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    with pytest.raises(CierreContablePermissionError) as exc:
        CierreContableService.adicionar(
            user=user,
            payload=_payload(
                cuenta_contable_cierre=cuenta_cierre.id,
                cuentas_contables_cerrar=[cuenta_cerrar.id],
            ),
        )
    assert exc.value.detail["errors"][0]["code"] == "CIECON_001"


@pytest.mark.django_db
def test_create_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    before = CierreContable.objects.count()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"
    assert CierreContable.objects.count() == before


@pytest.mark.django_db
def test_create_descripcion_mayor_250(api_client, admin):
    """Caso 5: validación de longitud máxima de la descripción."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            descripcion="X" * 251,
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CIECON_006"


@pytest.mark.django_db
def test_create_descripcion_duplicada(api_client, admin):
    """Caso 6: validación de unicidad de la descripción."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    CierreContable.objects.create(
        descripcion="Cierre ingresos y gastos",
        cuenta_de_cierre=cuenta_cierre,
        activo=True,
    )
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CIECON_002"


@pytest.mark.django_db
def test_create_tercero_inexistente(api_client, admin):
    """Caso 7: validación de existencia del tercero de cierre."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tercero_cierre=999999,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "TER_003"


@pytest.mark.django_db
def test_create_tercero_inactivo(api_client, admin):
    """Caso 8: validación de estado activo del tercero de cierre."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    tercero = _crear_tercero(activo=False)
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tercero_cierre=tercero.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "TER_007"


@pytest.mark.django_db
def test_create_centro_costo_inexistente(api_client, admin):
    """Caso 9: validación de existencia del centro de costo."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            centro_costo_cierre=999999,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "CENCOS_003"


@pytest.mark.django_db
def test_create_centro_costo_inactivo(api_client, admin):
    """Caso 10: validación de estado activo del centro de costo."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    centro = CentroDeCostoFactory(activo=False)
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            centro_costo_cierre=centro.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "CENCOS_007"


@pytest.mark.django_db
def test_create_tipo_comprobante_inexistente(api_client, admin):
    """Caso 11: validación de existencia del tipo de comprobante."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tipo_comprobante_cierre=999999,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "TIPCOMP_003"


@pytest.mark.django_db
def test_create_tipo_comprobante_inactivo(api_client, admin):
    """Caso 12: validación de estado activo del tipo de comprobante."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    tipo = TipoComprobanteFactory(activo=False)
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            tipo_comprobante_cierre=tipo.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "TIPCOMP_007"


@pytest.mark.django_db
def test_create_cuenta_cerrar_inexistente(api_client, admin):
    """Caso 13: validación de existencia de las cuentas contables a cerrar."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, _ = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[999999],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_create_cuenta_cerrar_inactiva(api_client, admin):
    """Caso 14: validación de estado activo de las cuentas contables a cerrar."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre, _ = _cuentas_base()
    cuenta_inactiva = PlanDeCuentasFactory(
        cuenta_contable="4195",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=False,
    )
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_inactiva.id],
        ),
        format="json",
    )
    assert response.status_code == 400
    assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
def test_create_omite_cuentas_dependientes_redundantes(api_client, admin):
    """Caso 15: exclusión de cuentas contables redundantes o dependientes."""
    api_client.force_authenticate(user=admin)
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable="5905",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    mayor = PlanDeCuentasFactory(
        cuenta_contable="41",
        descripcion="Ingresos operacionales",
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_padre=None,
        activo=True,
    )
    detalle = PlanDeCuentasFactory(
        cuenta_contable="4105",
        descripcion="Comercio al por mayor y menor",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_padre=mayor,
        activo=True,
    )

    response = api_client.post(
        URL,
        _payload(
            descripcion="Cierre con cuentas jerárquicas",
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[mayor.id, detalle.id],
        ),
        format="json",
    )

    assert response.status_code == 201
    data = response.data["data"]
    assert len(data["cuentas_contables_cerrar"]) == 1
    assert data["cuentas_contables_cerrar"][0]["cuenta_contable_cerrar"] == mayor.id
    assert data["cuentas_contables_cerrar"][0]["cuenta_contable_cerrar_cuenta"] == "41"

    cierre = CierreContable.objects.get(pk=data["id"])
    assert cierre.cuentas_cerrar.count() == 1
    assert cierre.cuentas_cerrar.first().cuenta_contable_cerrar_id == mayor.id


@pytest.mark.django_db
def test_create_rechaza_cuenta_cierre_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    _, cuenta_cerrar = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=999999,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
        ),
        format="json",
    )
    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_create_fuerza_activo_true(api_client, admin):
    api_client.force_authenticate(user=admin)
    cuenta_cierre, cuenta_cerrar = _cuentas_base()
    response = api_client.post(
        URL,
        _payload(
            cuenta_contable_cierre=cuenta_cierre.id,
            cuentas_contables_cerrar=[cuenta_cerrar.id],
            activo=False,
        ),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["activo"] is True
