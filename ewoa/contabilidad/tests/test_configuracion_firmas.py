import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from PIL import Image

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.services.estado_resultados_service import EstadoResultadosService
from ewoa.core.models.configuracion_general import ConfiguracionGeneral


@pytest.fixture
def periodo_2024_06(db):
    return PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.ABIERTO)


def _crear_imagen_dummy() -> SimpleUploadedFile:
    img = Image.new("RGBA", (100, 40), color=(0, 0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(
        "firma_test.png",
        buf.getvalue(),
        content_type="image/png",
    )


@pytest.mark.django_db
def test_configuracion_firmas_imagen_upload_and_delete(api_client, admin):
    api_client.force_authenticate(user=admin)
    url_imagen = "/api/contabilidad/configuracion/firmas/imagen/"

    # 1. Subir imagen válida para representante_legal
    archivo = _crear_imagen_dummy()
    resp_upload = api_client.post(
        url_imagen,
        {"slug": "representante_legal", "imagen": archivo},
        format="multipart",
    )
    assert resp_upload.status_code == 200
    assert resp_upload.data["data"]["slug"] == "representante_legal"
    assert "firma_url" in resp_upload.data["data"]
    assert resp_upload.data["data"]["firma_url"] != ""

    # Verificar que se guardó en ConfiguracionGeneral
    cfg = ConfiguracionGeneral.objects.filter(
        configuracion="representante_legal_firma"
    ).first()
    assert cfg is not None
    assert cfg.valor_texto != ""

    # 2. Consultar firmas y verificar firma_url
    get_resp = api_client.get("/api/contabilidad/configuracion/firmas/")
    assert get_resp.status_code == 200
    firmas = get_resp.data["data"]["firmas"]
    assert (
        firmas["representante_legal"]["firma_url"]
        == resp_upload.data["data"]["firma_url"]
    )

    # 3. Eliminar firma
    resp_delete = api_client.delete(f"{url_imagen}?slug=representante_legal")
    assert resp_delete.status_code == 200
    assert resp_delete.data["data"]["slug"] == "representante_legal"

    # Verificar que ya no existe en ConfiguracionGeneral
    assert not ConfiguracionGeneral.objects.filter(
        configuracion="representante_legal_firma"
    ).exists()


@pytest.mark.django_db
def test_configuracion_firmas_imagen_validaciones(api_client, admin, user):
    # Sin autenticación
    url_imagen = "/api/contabilidad/configuracion/firmas/imagen/"
    resp_unauth = api_client.post(
        url_imagen,
        {"slug": "representante_legal", "imagen": _crear_imagen_dummy()},
        format="multipart",
    )
    assert resp_unauth.status_code in (401, 403)

    # Con admin
    api_client.force_authenticate(user=admin)

    # Slug inválido
    resp_slug_inv = api_client.post(
        url_imagen,
        {"slug": "slug_inexistente", "imagen": _crear_imagen_dummy()},
        format="multipart",
    )
    assert resp_slug_inv.status_code == 400

    # Sin archivo
    resp_sin_img = api_client.post(
        url_imagen,
        {"slug": "contador"},
        format="multipart",
    )
    assert resp_sin_img.status_code == 400


@pytest.mark.django_db
def test_estado_resultados_pdf_con_imagen_de_firma(api_client, admin, periodo_2024_06):
    api_client.force_authenticate(user=admin)
    url_imagen = "/api/contabilidad/configuracion/firmas/imagen/"

    archivo = _crear_imagen_dummy()
    resp = api_client.post(
        url_imagen,
        {"slug": "representante_legal", "imagen": archivo},
        format="multipart",
    )
    assert resp.status_code == 200, resp.data

    ConfiguracionGeneral.objects.update_or_create(
        configuracion="representante_legal_nombre",
        defaults={"valor_texto": "Braulio Rep Legal"},
    )

    from ewoa.contabilidad.tests.test_estado_resultados_informe import _params_base

    contexto = EstadoResultadosService.build_report_context(
        admin,
        _params_base(incluir_firmas="true"),
    )
    html = render_to_string("pdf_templates/estado_resultados.html", contexto)

    rep_firma = contexto["firmas"]["representante_legal"]
    assert rep_firma["nombre"] == "Braulio Rep Legal"
    assert rep_firma["firma_base64"] is not None
    assert "data:image/png;base64," in html
    assert "Braulio Rep Legal" in html
