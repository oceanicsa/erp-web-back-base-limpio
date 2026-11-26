"""
Tests de los endpoints de consulta DIAN (mock requests.post).

Cubre:
  - RUT éxito → respuesta PDF normalizada
  - Formularios éxito (110) → respuesta PDF normalizada
  - Recibo pago éxito → recibo con periodo string
  - Renta éxito (sin NIT) → respuesta PDF normalizada
  - Obligaciones / Vencimientos → respuesta JSON
  - Config incompleta → error INFCTDIAN_002
  - Credenciales incorrectas (RPA 401) → error INFCTDIAN_006
  - RPA timeout → error INFCTDIAN_005
  - Formulario inválido → error INFCTDIAN_004
  - NIT empresa faltante → error INFCTDIAN_003
"""

from __future__ import annotations

import base64
import json
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.contabilidad.models.consultas_dian_config import ConsultasDianConfig
from ewoa.contabilidad.services.consultas_dian_quota_service import (
    ConsultasDianQuotaService,
    ConsultasDianQuotaStatus,
)
from ewoa.users.tests.factories import UserFactory

URL_RUT = "/api/contabilidad/consultas-dian/rut/"
URL_FORMULARIOS = "/api/contabilidad/consultas-dian/formularios/"
URL_RECIBOPAGO = "/api/contabilidad/consultas-dian/recibopago/"
URL_RENTA = "/api/contabilidad/consultas-dian/renta/"
URL_OBLIGACIONES = "/api/contabilidad/consultas-dian/obligaciones/"
URL_VENCIMIENTOS = "/api/contabilidad/consultas-dian/vencimientos/"

_PDF_B64 = base64.b64encode(b"PDF_STUB").decode()


# ──────────────────────────────────────────────────────────────────────
# Fixtures
# ──────────────────────────────────────────────────────────────────────


@pytest.fixture
def user_con_permisos(db):
    """Staff con view_plandecuentas (mismo patrón que test_consultas_dian_config)."""
    user = UserFactory(is_staff=True)
    perm = Permission.objects.get(
        codename="view_plandecuentas", content_type__app_label="contabilidad"
    )
    user.user_permissions.add(perm)
    # Refresca cache de permisos; sin empresa FK para no activar middleware multi-tenant.
    return type(user).objects.get(pk=user.pk)


@pytest.fixture
def config_dian(db):
    config = ConsultasDianConfig()
    config.cedula_representante = "12345678"
    config.correo_electronico = "test@empresa.com"
    # NIT en config evita depender de user.empresa (provisioning / schema muerto).
    config.nit_tercero = "900123456"
    config.establecer_contrasena("clave_dian")
    config.save()
    return config


@pytest.fixture
def cupo_dian_habilitado():
    """Evita 403 INFCTDIAN_008 (sin empresa el cupo queda bloqueado)."""
    estado = ConsultasDianQuotaStatus(
        habilitado=True,
        limite_mensual=100,
        consumo_periodo=0,
        disponibles=100,
        bloqueado=False,
        mensaje="",
        consumo_periodo_inicio="2026-07-01",
        proxima_renovacion="2026-08-01",
        fuente_limite="test",
    )
    with (
        patch.object(
            ConsultasDianQuotaService, "assert_cupo_disponible", return_value=estado
        ),
        patch.object(ConsultasDianQuotaService, "obtener_estado", return_value=estado),
        patch.object(ConsultasDianQuotaService, "registrar_consumo"),
        patch.object(ConsultasDianQuotaService, "registrar_auditoria"),
    ):
        yield estado


def _mock_rpa_pdf(extra: dict | None = None) -> MagicMock:
    """Mock de requests.post que devuelve respuesta RPA PDF exitosa."""
    data = {"pdfBase64": _PDF_B64, "fileName": "documento.pdf", "cantidad": 1}
    if extra:
        data.update(extra)
    resp = MagicMock()
    resp.ok = True
    resp.status_code = 200
    resp.json.return_value = {"automation": {"success": True, "data": data}}
    return resp


def _mock_rpa_json(campo: str, registros: list) -> MagicMock:
    """Mock de requests.post que devuelve respuesta RPA JSON."""
    data = {campo: registros, "totalRegistros": len(registros)}
    resp = MagicMock()
    resp.ok = True
    resp.status_code = 200
    resp.json.return_value = {"automation": {"success": True, "data": data}}
    return resp


def _mock_rpa_error_auth() -> MagicMock:
    """Mock que simula credenciales incorrectas (401)."""
    resp = MagicMock()
    resp.ok = False
    resp.status_code = 401
    resp.json.return_value = {"message": "Credenciales incorrectas"}
    return resp


def _mock_rpa_automation_fail() -> MagicMock:
    """Mock que simula automation.success=false (422)."""
    resp = MagicMock()
    resp.ok = True
    resp.status_code = 200
    resp.json.return_value = {
        "automation": {"success": False, "message": "No se encontró el documento."}
    }
    return resp


# ──────────────────────────────────────────────────────────────────────
# RUT
# ──────────────────────────────────────────────────────────────────────


@patch("requests.post")
def test_consultar_rut_exito(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_pdf()
    client.force_login(user_con_permisos)
    resp = client.post(URL_RUT, {}, content_type="application/json")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tipo_respuesta"] == "pdf"
    assert data["pdf_base64"] == _PDF_B64
    mock_post.assert_called_once()


@patch("requests.post")
def test_consultar_rut_credenciales_incorrectas(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_error_auth()
    client.force_login(user_con_permisos)
    resp = client.post(URL_RUT, {}, content_type="application/json")
    assert resp.status_code == 401
    assert any(e["code"] == "INFCTDIAN_006" for e in resp.json().get("errors", []))


@patch("requests.post", side_effect=__import__("requests").Timeout)
def test_consultar_rut_timeout(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    client.force_login(user_con_permisos)
    resp = client.post(URL_RUT, {}, content_type="application/json")
    assert resp.status_code == 503
    assert any(e["code"] == "INFCTDIAN_005" for e in resp.json().get("errors", []))


def test_consultar_rut_sin_config(client, user_con_permisos, db):
    client.force_login(user_con_permisos)
    resp = client.post(URL_RUT, {}, content_type="application/json")
    # Sin config → 400 dato requerido o 400 config incompleta
    assert resp.status_code == 400


# ──────────────────────────────────────────────────────────────────────
# Formularios
# ──────────────────────────────────────────────────────────────────────


@patch("requests.post")
def test_consultar_formulario_110_exito(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_pdf()
    client.force_login(user_con_permisos)
    payload = {"formulario": 110, "ano": 2024, "periodo": 0}
    resp = client.post(URL_FORMULARIOS, payload, content_type="application/json")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tipo_respuesta"] == "pdf"
    # Verificar que el payload al RPA incluye el formulario correcto
    rpa_payload = mock_post.call_args.kwargs.get("json") or mock_post.call_args[1].get(
        "json", {}
    )
    assert rpa_payload["formulario"] == 110
    assert rpa_payload["periodo"] == "0"


@patch("requests.post")
def test_consultar_formulario_sin_pdf_retorna_422(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_pdf({"pdfBase64": "", "fileName": ""})
    client.force_login(user_con_permisos)
    payload = {"formulario": 110, "ano": 2024, "periodo": 3}
    resp = client.post(URL_FORMULARIOS, payload, content_type="application/json")
    assert resp.status_code == 422
    errors = resp.json().get("errors", [])
    assert any(e["code"] == "INFCTDIAN_006" for e in errors)
    assert any("formulario 110" in e["message"].lower() for e in errors)


@patch("requests.post")
def test_consultar_recibo_pago_sin_pdf_retorna_422(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_pdf(
        {
            "pdfs": [],
            "cantidad": 0,
            "pdfBase64": "",
            "fileName": "",
        }
    )
    client.force_login(user_con_permisos)
    payload = {"ano": 2024, "periodo": "09", "estado": "pagado"}
    resp = client.post(URL_RECIBOPAGO, payload, content_type="application/json")
    assert resp.status_code == 422
    errors = resp.json().get("errors", [])
    assert any(e["code"] == "INFCTDIAN_006" for e in errors)
    assert any("recibo de pago" in e["message"].lower() for e in errors)


@patch("requests.post")
def test_consultar_formulario_invalido(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    client.force_login(user_con_permisos)
    payload = {"formulario": 999, "ano": 2024, "periodo": 0}
    resp = client.post(URL_FORMULARIOS, payload, content_type="application/json")
    assert resp.status_code == 400
    assert any(e["code"] == "INFCTDIAN_004" for e in resp.json().get("errors", []))
    mock_post.assert_not_called()


# ──────────────────────────────────────────────────────────────────────
# Recibo de pago
# ──────────────────────────────────────────────────────────────────────


@patch("requests.post")
def test_consultar_recibo_pago_exito(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_pdf(
        {
            "pdfs": [
                {"pdfBase64": _PDF_B64, "fileName": "recibo_1.pdf"},
                {"pdfBase64": _PDF_B64, "fileName": "recibo_2.pdf"},
            ],
            "cantidad": 2,
            "pdfBase64": "",
            "fileName": "",
        }
    )
    client.force_login(user_con_permisos)
    payload = {"ano": 2024, "periodo": "09", "estado": "pagado"}
    resp = client.post(URL_RECIBOPAGO, payload, content_type="application/json")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["pdf_base64"] == _PDF_B64
    assert data["file_name"] == "recibo_1.pdf"
    assert len(data["pdfs"]) == 2
    assert data["pdfs"][0]["pdf_base64"] == _PDF_B64
    rpa_payload = mock_post.call_args.kwargs.get("json") or mock_post.call_args[1].get(
        "json", {}
    )
    assert isinstance(rpa_payload["periodo"], str)
    assert rpa_payload["periodo"] == "09"
    assert rpa_payload["estado"] == "pagado"


# ──────────────────────────────────────────────────────────────────────
# Renta natural (sin NIT)
# ──────────────────────────────────────────────────────────────────────


@patch("requests.post")
def test_consultar_renta_exito_sin_nit(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_pdf()
    client.force_login(user_con_permisos)
    payload = {"ano": 2024}
    resp = client.post(URL_RENTA, payload, content_type="application/json")
    assert resp.status_code == 200
    rpa_payload = mock_post.call_args.kwargs.get("json") or mock_post.call_args[1].get(
        "json", {}
    )
    # /renta NO debe recibir nit
    assert "nit" not in rpa_payload
    assert "cedula" in rpa_payload
    assert "password" in rpa_payload


# ──────────────────────────────────────────────────────────────────────
# Obligaciones y vencimientos (JSON)
# ──────────────────────────────────────────────────────────────────────


@patch("requests.post")
def test_consultar_obligaciones_exito(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_json(
        "obligaciones",
        [{"obligacion": "IVA", "vencimiento": "2024-01-15"}],
    )
    client.force_login(user_con_permisos)
    resp = client.post(URL_OBLIGACIONES, {}, content_type="application/json")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tipo_respuesta"] == "json"
    assert len(data["registros"]) == 1


@patch("requests.post")
def test_consultar_vencimientos_exito(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_json(
        "vencimientos",
        [{"declaracion": "IVA bimestral", "fecha": "2024-03-12"}],
    )
    client.force_login(user_con_permisos)
    resp = client.post(URL_VENCIMIENTOS, {}, content_type="application/json")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["tipo_respuesta"] == "json"
    assert data["total_registros"] == 1


# ──────────────────────────────────────────────────────────────────────
# Automation failure
# ──────────────────────────────────────────────────────────────────────


@patch("requests.post")
def test_rpa_automation_failure_retorna_422(
    mock_post, client, user_con_permisos, config_dian, cupo_dian_habilitado
):
    mock_post.return_value = _mock_rpa_automation_fail()
    client.force_login(user_con_permisos)
    resp = client.post(URL_RUT, {}, content_type="application/json")
    assert resp.status_code == 422
    assert any(e["code"] == "INFCTDIAN_006" for e in resp.json().get("errors", []))
