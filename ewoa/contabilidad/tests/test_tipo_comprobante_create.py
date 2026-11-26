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


def _payload(**overrides):
    data = {
        "codigo": "FV",
        "descripcion": "Factura de venta",
        "clase": ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
        "activo": True,
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_create_ok_codigo_descripcion_activo_validos(api_client, admin):
    """Casos exitosos: codigo, descripcion y activo válidos → 201."""
    api_client.force_authenticate(user=admin)
    before = TipoComprobante.objects.count()
    response = api_client.post(URL, _payload(), format="json")
    assert response.status_code == 201
    assert (
        response.data["message"]
        == "Tipo de documento contabilidad registrado exitosamente"
    )
    assert response.data["data"]["codigo"] == "FV"
    assert response.data["data"]["descripcion"] == "Factura de venta"
    assert (
        response.data["data"]["clase"] == ClaseDocumentoComprobanteChoices.NOTA_CONTABLE
    )
    assert response.data["data"]["clase_desc"] == "Nota Contable"
    assert response.data["data"]["activo"] is True
    assert TipoComprobante.objects.count() == before + 1


@pytest.mark.django_db
def test_create_codigo_minusculas_a_mayusculas(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(codigo="nc", descripcion="Nota crédito"),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["codigo"] == "NC"


@pytest.mark.django_db
def test_create_sin_codigo_ultimo_000_asigna_001(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="000", descripcion="Base cero")
    payload = _payload()
    payload.pop("codigo")
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 201
    assert response.data["data"]["codigo"] == "001"


@pytest.mark.django_db
def test_create_sin_codigo_ultimo_009_asigna_010(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="009", descripcion="Noveno")
    payload = _payload(descripcion="Décimo tipo")
    payload.pop("codigo")
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 201
    assert response.data["data"]["codigo"] == "010"


@pytest.mark.django_db
def test_create_fuerza_activo_true(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(activo=False), format="json")
    assert response.status_code == 201
    assert response.data["data"]["activo"] is True


@pytest.mark.django_db
def test_create_descripcion_valida_unica_con_timestamps(api_client, admin):
    """Casos exitosos: descripción válida y única con created_at y updated_at."""
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(codigo="RC", descripcion="Recibo de caja único"),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["descripcion"] == "Recibo de caja único"
    assert response.data["data"]["id"] is not None
    assert response.data["data"]["created_at"]
    assert response.data["data"]["updated_at"]


@pytest.mark.django_db
@pytest.mark.auditlog
def test_create_genera_log_auditoria(api_client, admin):
    api_client.force_authenticate(user=admin)
    before = LogEntry.objects.get_for_model(TipoComprobante).count()
    response = api_client.post(URL, _payload(), format="json")
    assert response.status_code == 201
    after = LogEntry.objects.get_for_model(TipoComprobante).count()
    assert after == before + 1


@pytest.mark.django_db
def test_create_sin_permiso_servicio():
    user = UserFactory()
    with pytest.raises(TipoComprobantePermissionError) as exc:
        TipoComprobanteService.adicionar(
            user=user,
            payload={
                "descripcion": "Prueba",
                "clase": ClaseDocumentoComprobanteChoices.NOTA_CONTABLE,
            },
        )
    assert exc.value.detail["errors"][0]["code"] == "TIPCOMP_001"


@pytest.mark.django_db
def test_create_sin_permiso_api(api_client):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    before = TipoComprobante.objects.count()
    response = api_client.post(
        URL,
        _payload(descripcion="Sin permiso API"),
        format="json",
    )
    assert response.status_code == 403
    assert response.data["errors"][0]["code"] == "TIPCOMP_001"
    assert TipoComprobante.objects.count() == before


@pytest.mark.django_db
def test_create_sin_descripcion(api_client, admin):
    api_client.force_authenticate(user=admin)
    payload = _payload()
    payload.pop("descripcion")
    before = TipoComprobante.objects.count()
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_004"
    assert TipoComprobante.objects.count() == before


@pytest.mark.django_db
def test_create_descripcion_vacia(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(descripcion="   "), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_004"


@pytest.mark.django_db
def test_create_codigo_mayor_20(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(codigo="A" * 21), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_006"


@pytest.mark.django_db
def test_create_descripcion_mayor_250(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(descripcion="X" * 251), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_006"


@pytest.mark.django_db
def test_create_codigo_duplicado(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="FV", descripcion="Otra descripción")
    response = api_client.post(
        URL,
        _payload(descripcion="Factura duplicada código"),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_002"


@pytest.mark.django_db
def test_create_descripcion_duplicada(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="NC", descripcion="Factura de venta")
    response = api_client.post(
        URL,
        _payload(codigo="XX", descripcion="Factura de venta"),
        format="json",
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_002"


@pytest.mark.django_db
def test_create_codigo_auto_generado_ya_existe_tipcomp_002(
    api_client, admin, monkeypatch
):
    """Unicidad: código auto-asignado ya existente → TIPCOMP_002."""
    api_client.force_authenticate(user=admin)
    TipoComprobanteFactory(codigo="005", descripcion="Código ocupado")
    monkeypatch.setattr(
        "ewoa.contabilidad.services.tipo_comprobante_service._generar_codigo_automatico",
        lambda: "005",
    )
    payload = _payload(descripcion="Intento sin código manual")
    payload.pop("codigo")
    before = TipoComprobante.objects.count()
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_002"
    assert TipoComprobante.objects.count() == before


@pytest.mark.django_db
def test_create_recorta_espacios_codigo(api_client, admin):
    """Formato: recorta espacios en código antes de guardar."""
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(codigo="  ab  ", descripcion="Tipo espacios código"),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["codigo"] == "AB"


@pytest.mark.django_db
def test_create_recorta_espacios_descripcion(api_client, admin):
    """Formato: recorta espacios en descripción antes de guardar."""
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(codigo="DS", descripcion="  Descripción recortada  "),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["descripcion"] == "Descripción recortada"


@pytest.mark.django_db
def test_create_codigo_valido_normalizado(api_client, admin):
    """Formato: código válido se almacena en versión normalizada."""
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(codigo="nc-01", descripcion="Nota crédito normalizada"),
        format="json",
    )
    assert response.status_code == 201
    assert response.data["data"]["codigo"] == "NC-01"
    registro = TipoComprobante.objects.get(pk=response.data["data"]["id"])
    assert registro.codigo == "NC-01"


@pytest.mark.django_db
def test_create_exitoso_inserta_en_ctp_tipo_comprobante(api_client, admin):
    """Persistencia: creación exitosa inserta en ctp_tipo_comprobante."""
    api_client.force_authenticate(user=admin)
    response = api_client.post(
        URL,
        _payload(codigo="TB", descripcion="Tabla contable"),
        format="json",
    )
    assert response.status_code == 201
    assert TipoComprobante._meta.db_table == "ctp_tipo_comprobante"
    assert TipoComprobante.objects.filter(
        pk=response.data["data"]["id"],
        codigo="TB",
    ).exists()


@pytest.mark.django_db
def test_create_falla_no_persiste(api_client, admin):
    """Persistencia: fallo por validación no guarda registro."""
    api_client.force_authenticate(user=admin)
    before = TipoComprobante.objects.count()
    response = api_client.post(URL, _payload(descripcion=""), format="json")
    assert response.status_code == 400
    assert TipoComprobante.objects.count() == before


@pytest.mark.django_db
def test_create_sin_clase(api_client, admin):
    api_client.force_authenticate(user=admin)
    payload = _payload()
    payload.pop("clase")
    response = api_client.post(URL, payload, format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_004"


@pytest.mark.django_db
def test_create_clase_invalida(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(URL, _payload(clase=999), format="json")
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "TIPCOMP_006"


@pytest.mark.django_db
def test_create_falla_no_genera_log(api_client, admin):
    """Persistencia: fallo por validación no registra log."""
    api_client.force_authenticate(user=admin)
    before = LogEntry.objects.get_for_model(TipoComprobante).count()
    api_client.post(URL, _payload(descripcion=""), format="json")
    after = LogEntry.objects.get_for_model(TipoComprobante).count()
    assert after == before
