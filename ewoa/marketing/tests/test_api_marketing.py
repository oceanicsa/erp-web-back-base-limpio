"""API del módulo: permisos, CRUD de reglas y endpoint público de baja."""

import pytest
from django.urls import reverse

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.marketing.models.base import TipoCampaniaChoices, TipoDescuentoChoices
from ewoa.marketing.models.opt_out import OptOutMarketing
from ewoa.marketing.services.public_token_service import firmar_enlace_baja
from ewoa.marketing.tests.factories import (
    CuponFactory,
    PlantillaMensajeMarketingFactory,
    ReglaCampaniaFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def empresa_public():
    return SuscriptorEmpresaFactory()


@pytest.fixture(autouse=True)
def bind_public_marketing_tenant(monkeypatch):
    """Tests usan la BD default; producción enlaza el alias empresa_* real."""
    monkeypatch.setattr(
        "ewoa.marketing.middleware.bind_tenant_context_for_empresa",
        lambda empresa: "default",
    )


def _params_baja(email: str, empresa_id: int) -> dict:
    correo = email.strip().lower()
    return {
        "email": correo,
        "empresa": empresa_id,
        "token": firmar_enlace_baja(correo, empresa_id),
    }


def test_baja_publica_no_requiere_autenticacion(api_client, empresa_public):
    url = reverse("api:marketing:public-baja")
    params = _params_baja("cliente@test.com", empresa_public.id)

    respuesta = api_client.post(
        f"{url}?empresa={empresa_public.id}", params, format="json"
    )

    assert respuesta.status_code == 200
    assert OptOutMarketing.objects.filter(email="cliente@test.com").exists()


def test_baja_publica_es_idempotente(api_client, empresa_public):
    url = reverse("api:marketing:public-baja")
    params = _params_baja("cliente@test.com", empresa_public.id)

    api_client.post(f"{url}?empresa={empresa_public.id}", params, format="json")
    respuesta = api_client.post(
        f"{url}?empresa={empresa_public.id}", params, format="json"
    )

    assert respuesta.status_code == 200
    assert OptOutMarketing.objects.filter(email="cliente@test.com").count() == 1


def test_baja_publica_sin_email_falla(api_client, empresa_public):
    params = _params_baja("", empresa_public.id)
    params.pop("email")

    respuesta = api_client.post(
        f"{reverse('api:marketing:public-baja')}?empresa={empresa_public.id}",
        params,
        format="json",
    )

    assert respuesta.status_code == 400


def test_baja_publica_sin_empresa_falla(api_client):
    params = _params_baja("cliente@test.com", 1)
    respuesta = api_client.post(
        reverse("api:marketing:public-baja"),
        params,
        format="json",
    )

    assert respuesta.status_code == 400
    cuerpo = respuesta.json()
    texto = (cuerpo.get("message") or cuerpo.get("detail") or "").lower()
    if not texto and cuerpo.get("errors"):
        texto = str(cuerpo["errors"][0].get("message") or "").lower()
    assert "empresa" in texto


def test_baja_publica_get_no_muta(api_client, empresa_public):
    url = reverse("api:marketing:public-baja")
    params = _params_baja("cliente@test.com", empresa_public.id)

    respuesta = api_client.get(url, params)

    assert respuesta.status_code == 405
    assert not OptOutMarketing.objects.filter(email="cliente@test.com").exists()


def test_baja_publica_token_invalido_falla(api_client, empresa_public):
    url = reverse("api:marketing:public-baja")
    params = _params_baja("cliente@test.com", empresa_public.id)
    params["token"] = "invalido"

    respuesta = api_client.post(
        f"{url}?empresa={empresa_public.id}", params, format="json"
    )

    assert respuesta.status_code == 400
    assert not OptOutMarketing.objects.filter(email="cliente@test.com").exists()


def test_baja_publica_post_con_empresa_en_query(api_client, empresa_public):
    url = reverse("api:marketing:public-baja")
    params = _params_baja("post-baja@test.com", empresa_public.id)
    respuesta = api_client.post(
        f"{url}?empresa={empresa_public.id}",
        params,
        format="json",
    )

    assert respuesta.status_code == 200
    assert OptOutMarketing.objects.filter(email="post-baja@test.com").exists()


def test_listar_campanas_requiere_autenticacion(api_client):
    respuesta = api_client.get(reverse("api:marketing:campanas"))

    assert respuesta.status_code in (401, 403)


def test_admin_lista_campanas_fijas(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlantillaMensajeMarketingFactory(tipo_campania=TipoCampaniaChoices.CUMPLEANOS)

    respuesta = api_client.get(reverse("api:marketing:campanas"))

    assert respuesta.status_code == 200
    assert isinstance(respuesta.data, list)


def test_patch_campana_actualiza_descuento(api_client, admin):
    api_client.force_authenticate(user=admin)
    plantilla = PlantillaMensajeMarketingFactory(
        tipo_campania=TipoCampaniaChoices.CUMPLEANOS
    )
    regla = ReglaCampaniaFactory(
        tipo=TipoCampaniaChoices.CUMPLEANOS,
        plantilla=plantilla,
        tipo_descuento=TipoDescuentoChoices.PORCENTAJE,
        valor_descuento=10,
    )

    respuesta = api_client.patch(
        reverse("api:marketing:campana-detalle", args=["CUMPLEANOS"]),
        {"tipo_descuento": "VALOR", "valor_descuento": "25000"},
        format="json",
    )

    assert respuesta.status_code == 200
    assert respuesta.data["tipo_descuento"] == "VALOR"
    regla.refresh_from_db()
    assert str(regla.valor_descuento) == "25000.00"


def test_redimir_cupon_por_api(api_client, admin, cliente):
    api_client.force_authenticate(user=admin)
    cupon = CuponFactory(tercero=cliente)

    respuesta = api_client.post(
        reverse("api:marketing:cupones-redimir"),
        {"codigo": cupon.codigo, "tercero": cliente.id},
        format="json",
    )

    assert respuesta.status_code == 200
    assert respuesta.data["estado"] == "REDIMIDO"


def test_redimir_cupon_inexistente_por_api(api_client, admin):
    api_client.force_authenticate(user=admin)

    respuesta = api_client.post(
        reverse("api:marketing:cupones-redimir"),
        {"codigo": "NOEXISTE"},
        format="json",
    )

    assert respuesta.status_code == 404


def test_visitas_disponibles_por_api(api_client, admin, cliente):
    from ewoa.marketing.tests.factories import VisitaClienteFactory

    api_client.force_authenticate(user=admin)
    VisitaClienteFactory.create_batch(2, tercero=cliente)

    respuesta = api_client.get(
        reverse("api:marketing:visitas-disponibles"), {"tercero": cliente.id}
    )

    assert respuesta.status_code == 200
    assert respuesta.data["visitas_disponibles"] == 2


def test_validar_cupon_por_api_normaliza_minusculas(api_client, admin, cliente):
    api_client.force_authenticate(user=admin)
    cupon = CuponFactory(tercero=cliente, codigo="ZX98QW76")

    respuesta = api_client.post(
        reverse("api:marketing:cupones-validar"),
        {"codigo": "zx98qw76", "tercero": cliente.id},
        format="json",
    )

    assert respuesta.status_code == 200
    assert respuesta.data["codigo"] == "ZX98QW76"


def test_preview_plantilla_por_api(api_client, admin):
    api_client.force_authenticate(user=admin)
    plantilla = PlantillaMensajeMarketingFactory()

    respuesta = api_client.post(
        reverse("api:marketing:plantillas-preview", args=[plantilla.id]),
        {"cliente": "Ana"},
        format="json",
    )

    assert respuesta.status_code == 200
    assert "Ana" in respuesta.data["asunto"]
    assert "TEST1234" not in respuesta.data["html"]
    assert "cancela tu suscripción" in respuesta.data["html"]


def test_patch_configuracion(api_client, admin):
    api_client.force_authenticate(user=admin)

    respuesta = api_client.patch(
        reverse("api:marketing:configuracion"),
        {
            "remitente_email": "marketing@test.com",
            "remitente_nombre": "Mi Empresa",
        },
        format="json",
    )

    assert respuesta.status_code == 200
    assert respuesta.data["remitente_email"] == "marketing@test.com"
    assert respuesta.data["remitente_nombre"] == "Mi Empresa"


def test_reporte_resumen_por_api(api_client, admin, cliente):
    api_client.force_authenticate(user=admin)
    CuponFactory(tercero=cliente)

    respuesta = api_client.get(reverse("api:marketing:reportes-resumen"))

    assert respuesta.status_code == 200
    assert respuesta.data["cupones_emitidos"] == 1
    assert "tasa_redencion" in respuesta.data


def test_reporte_resumen_requiere_autenticacion(api_client):
    respuesta = api_client.get(reverse("api:marketing:reportes-resumen"))

    assert respuesta.status_code in (401, 403, 412)
