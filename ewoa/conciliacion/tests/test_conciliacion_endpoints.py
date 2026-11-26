"""
Tests de integración para los endpoints del módulo de conciliación.

Ejecutar con:
    docker compose -f testing.local.yml -p erp-web-back-dev exec -T django \
        pytest ewoa/conciliacion/tests/test_conciliacion_endpoints.py -q --tb=short
"""

from __future__ import annotations

import base64
import json
from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.users.tests.factories import UserFactory

# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def api_client(db):
    """Cliente API autenticado con usuario + empresa via factories."""
    empresa = SuscriptorEmpresaFactory(
        nit="900111222",
        razon_social="Empresa Test Conciliación",
    )
    user = UserFactory(empresa=empresa)
    client = APIClient()
    client.force_authenticate(user=user)
    client.user = user
    client.empresa = empresa
    return client


def _params_empresa(api_client, **extra):
    """Query params con empresaId requerido por la spec."""
    params = {"empresaId": api_client.empresa.id}
    params.update(extra)
    return params


# ── Tests SSO ─────────────────────────────────────────────────────────────────


@pytest.mark.django_db
class TestConciliacionSso:

    @patch(
        "ewoa.conciliacion.views.conciliacion_sso_view.empresa_tiene_modulo_contabilidad",
        return_value=False,
    )
    def test_sso_sin_modulo_contabilidad_403(self, mock_mod, api_client):
        resp = api_client.post("/api/auth/conciliacion-sso/")
        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert "Contabilidad" in resp.data["detail"]

    @override_settings(
        CONCILIACION_SSO_PORTAL_URL="https://conciliacion.test.com",
        CONCILIACION_JWT_SECRET="test-secret-key-12345",
    )
    @patch(
        "ewoa.conciliacion.views.conciliacion_sso_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    @patch("ewoa.conciliacion.services.conciliacion_sso_service.requests.post")
    def test_sso_exito(self, mock_post, mock_mod, api_client):
        """ERP envía token+apiBaseUrl; Portal responde redirect_url."""
        import jwt as pyjwt

        mock_response = mock_post.return_value
        mock_response.status_code = 200
        mock_response.text = ""
        mock_response.json.return_value = {
            "redirect_url": "https://conciliacion.test.com/app?session=abc",
        }
        mock_response.headers = {}

        resp = api_client.post("/api/auth/conciliacion-sso/")
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["url"] == "https://conciliacion.test.com/app?session=abc"

        call_args = mock_post.call_args
        payload = call_args.kwargs.get("json") or call_args[1].get("json")
        assert payload["nit"] == "900111222"
        assert payload["origen"] == "Erp-web"
        assert payload["empresa"] == "Empresa Test Conciliación"
        assert payload["empresaId"] == api_client.empresa.id
        assert payload["usuarioId"] == api_client.user.id
        assert "token" in payload
        assert payload["apiBaseUrl"].endswith("/api/")

        claims = pyjwt.decode(
            payload["token"],
            "test-secret-key-12345",
            algorithms=["HS256"],
        )
        assert claims["empresaId"] == api_client.empresa.id
        assert claims["usuarioId"] == api_client.user.id
        assert claims["origen"] == "Erp-web"
        assert claims["nit"] == "900111222"

        headers = call_args.kwargs.get("headers") or call_args[1].get("headers")
        assert headers["x-oc-origen"] == "Erp-web"
        assert headers["x-oc-empresa"] == "900111222"
        assert headers["x-oc-oceanic"] == "900111222"

    @override_settings(
        CONCILIACION_SSO_PORTAL_URL="https://conciliacion.test.com",
        CONCILIACION_JWT_SECRET="test-secret-key-12345",
        API_PUBLIC_URL="https://api.pymesoftware.co/api",
    )
    @patch(
        "ewoa.conciliacion.views.conciliacion_sso_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    @patch("ewoa.conciliacion.services.conciliacion_sso_service.requests.post")
    def test_sso_prioriza_api_public_url_configurada(
        self, mock_post, mock_mod, api_client
    ):
        """Si API_PUBLIC_URL está definida en settings, se envía esa base exacta al Portal."""
        mock_response = mock_post.return_value
        mock_response.status_code = 200
        mock_response.text = ""
        mock_response.json.return_value = {
            "redirect_url": "https://conciliacion.test.com/app",
        }
        mock_response.headers = {}

        resp = api_client.post("/api/auth/conciliacion-sso/")
        assert resp.status_code == status.HTTP_200_OK

        call_args = mock_post.call_args
        payload = call_args.kwargs.get("json") or call_args[1].get("json")
        assert payload["apiBaseUrl"] == "https://api.pymesoftware.co/api/"

    @override_settings(
        CONCILIACION_SSO_PORTAL_URL="https://conciliacion.test.com",
        CONCILIACION_JWT_SECRET="test-secret-key-12345",
    )
    @patch(
        "ewoa.conciliacion.views.conciliacion_sso_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    @patch("ewoa.conciliacion.services.conciliacion_sso_service.requests.post")
    def test_sso_portal_devuelve_access_token(self, mock_post, mock_mod, api_client):
        """Si el Portal devuelve access_token de sesión, el front entra con ese token."""
        mock_response = mock_post.return_value
        mock_response.status_code = 200
        mock_response.text = ""
        mock_response.json.return_value = {"access_token": "portal-session-token-abc"}
        mock_response.headers = {}

        resp = api_client.post("/api/auth/conciliacion-sso/")
        assert resp.status_code == status.HTTP_200_OK
        assert (
            resp.data["url"]
            == "https://conciliacion.test.com/?token=portal-session-token-abc"
        )

    @override_settings(
        CONCILIACION_SSO_PORTAL_URL="https://conciliacion.test.com",
        CONCILIACION_JWT_SECRET="test-secret-key-12345",
    )
    @patch(
        "ewoa.conciliacion.views.conciliacion_sso_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    @patch("ewoa.conciliacion.services.conciliacion_sso_service.requests.post")
    def test_sso_sin_url_ni_token_503(self, mock_post, mock_mod, api_client):
        """Si el Portal responde 200 pero sin redirect_url ni token de sesión, falla 503 sin filtrar JWT."""
        mock_response = mock_post.return_value
        mock_response.status_code = 200
        mock_response.text = ""
        mock_response.json.return_value = {"ok": True}
        mock_response.headers = {}

        resp = api_client.post("/api/auth/conciliacion-sso/")
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert "no devolvió una URL" in resp.data["detail"]

    @override_settings(
        CONCILIACION_SSO_PORTAL_URL="",
        CONCILIACION_JWT_SECRET="test-secret",
    )
    @patch(
        "ewoa.conciliacion.views.conciliacion_sso_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_sso_sin_portal_url_503(self, mock_mod, api_client):
        resp = api_client.post("/api/auth/conciliacion-sso/")
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    def test_sso_no_autenticado_401(self):
        client = APIClient()
        resp = client.post("/api/auth/conciliacion-sso/")
        assert resp.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )


# ── Tests Auxiliar Contable ───────────────────────────────────────────────────


@pytest.mark.django_db
class TestConciliacionAuxiliar:

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=False,
    )
    def test_auxiliar_sin_contabilidad_403(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/auxiliar/",
            _params_empresa(
                api_client,
                fechaInicial="2026-01-01",
                fechaFinal="2026-01-31",
            ),
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_auxiliar_sin_empresa_id_400(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/auxiliar/",
            {
                "fechaInicial": "2026-01-01",
                "fechaFinal": "2026-01-31",
            },
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "empresaId" in resp.data["detail"]

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_auxiliar_empresa_id_no_autorizada_403(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/auxiliar/",
            {
                "empresaId": api_client.empresa.id + 9999,
                "fechaInicial": "2026-01-01",
                "fechaFinal": "2026-01-31",
            },
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_auxiliar_ruta_spec_contabilidad(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/contabilidad/auxiliar/",
            _params_empresa(
                api_client,
                fechaInicial="2099-01-01",
                fechaFinal="2099-01-31",
            ),
        )
        assert resp.status_code == status.HTTP_200_OK
        assert "data" in resp.data

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_auxiliar_sin_fechas_400(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/auxiliar/", _params_empresa(api_client)
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "fechaInicial" in resp.data["detail"]

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_auxiliar_fecha_invalida_400(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/auxiliar/",
            _params_empresa(
                api_client,
                fechaInicial="invalida",
                fechaFinal="2026-01-31",
            ),
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_auxiliar_sin_datos_retorna_base64_vacio(self, mock_mod, api_client):
        """Con un rango sin datos debe retornar base64 de array vacío."""
        resp = api_client.get(
            "/api/conciliacion/auxiliar/",
            _params_empresa(
                api_client,
                fechaInicial="2099-01-01",
                fechaFinal="2099-01-31",
            ),
        )
        assert resp.status_code == status.HTTP_200_OK
        assert "data" in resp.data
        assert "saldo_inicial" in resp.data
        assert isinstance(resp.data["saldo_inicial"], list)
        decoded = json.loads(base64.b64decode(resp.data["data"]))
        assert decoded == []

    @patch(
        "ewoa.conciliacion.views.auxiliar_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_auxiliar_rango_invertido_400(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/auxiliar/",
            _params_empresa(
                api_client,
                fechaInicial="2026-12-31",
                fechaFinal="2026-01-01",
            ),
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "mayor" in resp.data["detail"]


# ── Tests Documentos Electrónicos ─────────────────────────────────────────────


@pytest.mark.django_db
class TestConciliacionDocumentosElectronicos:

    @patch(
        "ewoa.conciliacion.views.documentos_electronicos_view.empresa_tiene_modulo_contabilidad",
        return_value=False,
    )
    def test_docs_electronicos_sin_contabilidad_403(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/documentos-electronicos/",
            _params_empresa(
                api_client,
                fechaInicial="2026-01-01",
                fechaFinal="2026-01-31",
            ),
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @patch(
        "ewoa.conciliacion.views.documentos_electronicos_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_docs_electronicos_sin_empresa_id_400(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/documentos-electronicos/",
            {
                "fechaInicial": "2026-01-01",
                "fechaFinal": "2026-01-31",
            },
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    @patch(
        "ewoa.conciliacion.views.documentos_electronicos_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_docs_electronicos_ruta_spec(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/documentos-electronicos/",
            _params_empresa(
                api_client,
                fechaInicial="2099-01-01",
                fechaFinal="2099-01-31",
            ),
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data == []

    @patch(
        "ewoa.conciliacion.views.documentos_electronicos_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_docs_electronicos_sin_fechas_400(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/documentos-electronicos/", _params_empresa(api_client)
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    @patch(
        "ewoa.conciliacion.views.documentos_electronicos_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_docs_electronicos_rango_invertido_400(self, mock_mod, api_client):
        resp = api_client.get(
            "/api/conciliacion/documentos-electronicos/",
            _params_empresa(
                api_client,
                fechaInicial="2026-12-31",
                fechaFinal="2026-01-01",
            ),
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "mayor" in resp.data["detail"]

    @patch(
        "ewoa.conciliacion.views.documentos_electronicos_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_docs_electronicos_sin_datos_retorna_lista_vacia(
        self, mock_mod, api_client
    ):
        resp = api_client.get(
            "/api/conciliacion/documentos-electronicos/",
            _params_empresa(
                api_client,
                fechaInicial="2099-01-01",
                fechaFinal="2099-01-31",
            ),
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data == []


@pytest.mark.django_db
class TestConciliacionDocumentosPendientes:

    @patch(
        "ewoa.conciliacion.views.documentos_pendientes_view.empresa_tiene_modulo_contabilidad",
        return_value=False,
    )
    def test_documentos_pendientes_sin_contabilidad_403(self, mock_mod, api_client):
        resp = api_client.post(
            "/api/conciliacion/documentos-pendientes/",
            [
                {
                    "cufe": "X",
                    "tipo_documento": "FC",
                    "nit": "123",
                    "fecha": "2026-01-01",
                }
            ],
            format="json",
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @patch(
        "ewoa.conciliacion.views.documentos_pendientes_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    @patch(
        "ewoa.conciliacion.views.documentos_pendientes_view.recibir_documentos_pendientes"
    )
    def test_documentos_pendientes_body_invalido_400(
        self, mock_recibir, mock_mod, api_client
    ):
        from ewoa.conciliacion.errors.errores_conciliacion import (
            ConciliacionParametroRequeridoError,
        )

        mock_recibir.side_effect = ConciliacionParametroRequeridoError(
            "El body debe ser un array JSON de documentos."
        )
        resp = api_client.post(
            "/api/conciliacion/documentos-pendientes/",
            {"cufe": "solo-un-objeto"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    @override_settings(CONCILIACION_JWT_SECRET="test-secret-key-12345")
    @patch(
        "ewoa.conciliacion.views.documentos_pendientes_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    @patch(
        "ewoa.conciliacion.views.documentos_pendientes_view.recibir_documentos_pendientes"
    )
    def test_documentos_pendientes_exito(self, mock_recibir, mock_mod, api_client):
        mock_recibir.return_value = [
            {"cufe": "CUFE-1", "documento_id": 99, "estado": "creado"}
        ]
        resp = api_client.post(
            "/api/conciliacion/documentos-pendientes/",
            [
                {
                    "cufe": "CUFE-1",
                    "tipo_documento": "FC",
                    "nit": "900111222",
                    "fecha": "2026-01-01",
                    "folio": "100",
                }
            ],
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["resultados"][0]["estado"] == "creado"

    @patch(
        "ewoa.conciliacion.views.documentos_pendientes_view.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_documentos_pendientes_empresa_id_query_invalida_403(
        self, mock_mod, api_client
    ):
        resp = api_client.post(
            "/api/conciliacion/documentos-pendientes/?empresaId=99999",
            [{"cufe": "CUFE-1"}],
            format="json",
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
class TestConciliacionContabilizar:
    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=False,
    )
    def test_contabilizar_sin_contabilidad_403(self, mock_mod, api_client):
        resp = api_client.post(
            "/api/contabilidad/contabilizar/",
            [{"referencia": "FEL-1"}],
            format="json",
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.contabilizar_desde_portal"
    )
    def test_contabilizar_exito(self, mock_srv, mock_mod, api_client):
        mock_srv.return_value = [
            {"indice": 0, "documento_id": 12, "estado": "encolado"}
        ]
        resp = api_client.post(
            "/api/contabilidad/contabilizar/",
            [{"cufe": "CUFE-1", "referencia": "FEL-1"}],
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["resultados"][0]["estado"] == "encolado"

    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_contabilizar_cuenta_inexistente_400(self, mock_mod, api_client):
        resp = api_client.post(
            "/api/contabilidad/contabilizar/",
            [
                {
                    "fecha": "2026-06-05",
                    "valor": 250000,
                    "descripcion": "Comisión Bancaria",
                    "tipoMovimiento": "DEBITO",
                    "referencia": "BAN-2541",
                    "cuentaBanco": "11100503",
                    "cuentaContable": "99999999",
                }
            ],
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "cuentas_invalidas" in resp.data
        cuentas = [item["cuenta"] for item in resp.data["cuentas_invalidas"]]
        assert "99999999" in cuentas

    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_contabilizar_sin_parametrizacion_no_genera_asiento(
        self, mock_mod, api_client
    ):
        from ewoa.contabilidad.models.plan_de_cuentas import (
            PlanDeCuentas,
            TipoCuentaChoices,
        )

        PlanDeCuentas.objects.get_or_create(
            cuenta_contable="51152001",
            defaults={
                "descripcion": "Gasto test conciliación",
                "tipo_cuenta": TipoCuentaChoices.DETALLE,
                "naturaleza": "D",
                "activo": True,
            },
        )
        PlanDeCuentas.objects.get_or_create(
            cuenta_contable="11100503",
            defaults={
                "descripcion": "Banco test conciliación",
                "tipo_cuenta": TipoCuentaChoices.DETALLE,
                "naturaleza": "D",
                "activo": True,
            },
        )
        resp = api_client.post(
            "/api/contabilidad/contabilizar/",
            [
                {
                    "fecha": "2026-06-05",
                    "valor": 250000,
                    "descripcion": "Comisión Bancaria",
                    "tipoMovimiento": "DEBITO",
                    "referencia": "BAN-2541",
                    "cuentaBanco": "11100503",
                    "cuentaContable": "51152001",
                }
            ],
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["resultados"][0]["estado"] == "error"
        assert "parametrización" in resp.data["resultados"][0]["mensaje"].lower()

    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_contabilizar_cuenta_banco_inexistente_400(self, mock_mod, api_client):
        from ewoa.contabilidad.models.plan_de_cuentas import (
            PlanDeCuentas,
            TipoCuentaChoices,
        )

        PlanDeCuentas.objects.get_or_create(
            cuenta_contable="51152099",
            defaults={
                "descripcion": "Gasto test",
                "tipo_cuenta": TipoCuentaChoices.DETALLE,
                "naturaleza": "D",
                "activo": True,
            },
        )
        resp = api_client.post(
            "/api/contabilidad/contabilizar/",
            [
                {
                    "fecha": "2026-06-05",
                    "valor": 250000,
                    "descripcion": "Comisión Bancaria",
                    "tipoMovimiento": "DEBITO",
                    "referencia": "BAN-2541",
                    "cuentaBanco": "00000001",
                    "cuentaContable": "51152099",
                }
            ],
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        cuentas = [item["cuenta"] for item in resp.data["cuentas_invalidas"]]
        assert "00000001" in cuentas

    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_contabilizar_body_vacio_400(self, mock_mod, api_client):
        resp = api_client.post("/api/contabilidad/contabilizar/", [], format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_contabilizar_objeto_en_vez_de_lista_400(self, mock_mod, api_client):
        resp = api_client.post(
            "/api/contabilidad/contabilizar/",
            {"fecha": "2026-06-05"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    @patch(
        "ewoa.contabilidad.views.conciliacion_contabilizar.empresa_tiene_modulo_contabilidad",
        return_value=True,
    )
    def test_contabilizar_empresa_id_query_invalida_403(self, mock_mod, api_client):
        resp = api_client.post(
            "/api/contabilidad/contabilizar/?empresaId=99999",
            [{"fecha": "2026-06-05"}],
            format="json",
        )
        assert resp.status_code == status.HTTP_403_FORBIDDEN
