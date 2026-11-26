import pytest

from ewoa.audit.models import LogEntry
from ewoa.contabilidad.errors import TipoComprobantePermissionError
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.tipo_comprobante_service import TipoComprobanteService
from ewoa.contabilidad.tests.factories import TipoComprobanteFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/tipos-comprobantes/"


def _payload_for(tipo, **overrides):
    data = {
        "codigo": tipo.codigo,
        "descripcion": tipo.descripcion,
        "clase": tipo.clase_documento,
        "activo": tipo.activo,
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_update_ok_clase_persiste(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(
        codigo="GB",
        descripcion="Gastos",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
    )
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(
            tipo,
            clase=ClaseDocumentoComprobanteChoices.GASTOS_BANCARIOS,
        ),
        format="json",
    )
    assert response.status_code == 200
    assert (
        response.data["data"]["clase"]
        == ClaseDocumentoComprobanteChoices.GASTOS_BANCARIOS
    )
    assert response.data["data"]["clase_desc"] == "Gastos Bancarios"
    tipo.refresh_from_db()
    assert tipo.clase_documento == ClaseDocumentoComprobanteChoices.GASTOS_BANCARIOS


@pytest.mark.django_db
def test_partial_update_solo_clase(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(
        clase_documento=ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
    )
    response = api_client.patch(
        f"{URL}{tipo.id}/",
        {"clase": ClaseDocumentoComprobanteChoices.DEPRECIACION},
        format="json",
    )
    assert response.status_code == 200
    assert (
        response.data["data"]["clase"] == ClaseDocumentoComprobanteChoices.DEPRECIACION
    )
    tipo.refresh_from_db()
    assert tipo.clase_documento == ClaseDocumentoComprobanteChoices.DEPRECIACION


@pytest.mark.django_db
def test_update_ok_codigo_descripcion_activo(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="Factura actualizada", activo=False),
        format="json",
    )
    assert response.status_code == 200
    assert (
        response.data["message"]
        == "Tipo de documento contabilidad actualizado exitosamente"
    )
    assert response.data["data"]["descripcion"] == "Factura actualizada"
    assert response.data["data"]["activo"] is False


@pytest.mark.django_db
def test_update_codigo_valido_unico(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="AA", descripcion="Tipo A")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="BB"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["codigo"] == "BB"
    tipo.refresh_from_db()
    assert tipo.codigo == "BB"


@pytest.mark.django_db
def test_update_descripcion_valida_unica(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="RC", descripcion="Recibo")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="Recibo de caja"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["descripcion"] == "Recibo de caja"


@pytest.mark.django_db
def test_update_activo_false(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(activo=True)
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, activo=False),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["activo"] is False


@pytest.mark.django_db
def test_update_activo_true(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(activo=False)
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, activo=True),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["activo"] is True


@pytest.mark.django_db
def test_update_sin_enviar_activo_conserva_valor(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="NC", descripcion="Nota", activo=False)
    payload = _payload_for(tipo, descripcion="Nota actualizada")
    payload.pop("activo")
    response = api_client.put(f"{URL}{tipo.id}/", payload, format="json")
    assert response.status_code == 200
    assert response.data["data"]["activo"] is False


@pytest.mark.django_db
def test_update_codigo_minusculas_a_mayusculas(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="XX", descripcion="Tipo X")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="nc-01"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["codigo"] == "NC-01"


@pytest.mark.django_db
@pytest.mark.auditlog
def test_update_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    before = LogEntry.objects.get_for_model(TipoComprobante).count()
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="Con log"),
        format="json",
    )
    assert response.status_code == 200
    after = LogEntry.objects.get_for_model(TipoComprobante).count()
    assert after == before + 1


@pytest.mark.django_db
def test_update_sin_permiso_servicio():
    user = UserFactory()
    tipo = TipoComprobanteFactory()
    with pytest.raises(TipoComprobantePermissionError) as exc:
        TipoComprobanteService.modificar(
            user=user,
            tipo=tipo,
            payload={
                "codigo": "FV",
                "descripcion": "X",
                "clase": ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
            },
        )
    assert exc.value.detail["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_update_sin_permiso_api(api_client):
    user = UserFactory()
    tipo = TipoComprobanteFactory()
    api_client.force_authenticate(user=user)
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="Sin permiso"),
        format="json",
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_partial_update_solo_descripcion(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura")
    response = api_client.patch(
        f"{URL}{tipo.id}/",
        {"descripcion": "Solo descripción cambiada"},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["codigo"] == "FV"
    assert response.data["data"]["descripcion"] == "Solo descripción cambiada"


@pytest.mark.django_db
def test_update_id_inexistente(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.put(
        f"{URL}999999/",
        {
            "codigo": "FV",
            "descripcion": "X",
            "clase": ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
        },
        format="json",
    )
    assert response.status_code == 404
    assert response.data["errors"][0]["code"] == "TIPCOMP_003"


@pytest.mark.django_db
@pytest.mark.parametrize("campo", ["codigo", "descripcion", "clase"])
def test_update_sin_campo_requerido(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    payload = _payload_for(tipo)
    payload.pop(campo)
    response = api_client.put(f"{URL}{tipo.id}/", payload, format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_004"


@pytest.mark.django_db
@pytest.mark.parametrize("campo", ["codigo", "descripcion"])
def test_update_campo_vacio_o_espacios(api_client, admin, campo):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, **{campo: "   "}),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_004"


@pytest.mark.django_db
def test_update_clase_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, clase=999),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_006"


@pytest.mark.django_db
def test_update_codigo_mayor_20(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="A" * 21),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_006"


@pytest.mark.django_db
def test_update_descripcion_mayor_250(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="X" * 251),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_006"


@pytest.mark.django_db
def test_update_codigo_duplicado_otro_registro(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="FV", descripcion="Otro")
    tipo = TipoComprobanteFactory(codigo="NC", descripcion="Nota")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="FV"),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_002"


@pytest.mark.django_db
def test_update_descripcion_duplicada_otro_registro(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="FV", descripcion="Factura venta")
    tipo = TipoComprobanteFactory(codigo="NC", descripcion="Nota")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="Factura venta"),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_002"


@pytest.mark.django_db
def test_update_mismo_codigo_sin_error_unicidad(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="FV", descripcion="Factura editada"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["codigo"] == "FV"


@pytest.mark.django_db
def test_update_misma_descripcion_sin_error_unicidad(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FV", descripcion="Factura")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="NC", descripcion="Factura"),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["descripcion"] == "Factura"


@pytest.mark.django_db
def test_update_recorta_espacios_codigo(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="AA", descripcion="Tipo")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="  bb  "),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["codigo"] == "BB"


@pytest.mark.django_db
def test_update_recorta_espacios_descripcion(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="DS", descripcion="Antes")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="  Después  "),
        format="json",
    )
    assert response.status_code == 200
    assert response.data["data"]["descripcion"] == "Después"


@pytest.mark.django_db
def test_update_codigo_invalido_tipcomp_006(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo="cod con espacio"),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_006"


@pytest.mark.django_db
def test_update_exitoso_persiste_en_bd(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="TB", descripcion="Antes")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="Después en BD"),
        format="json",
    )
    assert response.status_code == 200
    tipo.refresh_from_db()
    assert tipo.descripcion == "Después en BD"


@pytest.mark.django_db
def test_update_falla_no_modifica_bd(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory(codigo="FX", descripcion="Original")
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion=""),
        format="json",
    )
    assert response.status_code == 400
    tipo.refresh_from_db()
    assert tipo.descripcion == "Original"
    assert tipo.codigo == "FX"


@pytest.mark.django_db
def test_update_falla_no_genera_log(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    before = LogEntry.objects.get_for_model(TipoComprobante).count()
    api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, codigo=""),
        format="json",
    )
    after = LogEntry.objects.get_for_model(TipoComprobante).count()
    assert after == before


@pytest.mark.django_db
def test_update_actualiza_updated_at(api_client, admin):
    api_client.force_authenticate(user=admin)
    tipo = TipoComprobanteFactory()
    updated_at_antes = tipo.updated_at
    response = api_client.put(
        f"{URL}{tipo.id}/",
        _payload_for(tipo, descripcion="Cambio timestamp"),
        format="json",
    )
    assert response.status_code == 200
    tipo.refresh_from_db()
    assert tipo.updated_at >= updated_at_antes
    assert response.data["data"]["updated_at"]
