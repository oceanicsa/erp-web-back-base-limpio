"""Envío real de certificados por correo (SES) — revisión visual en bandeja."""

import os

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.tercero import TerceroEmail
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.tests.test_certificado_retefuente_informe import (
    URL as URL_RETEFUENTE,
)
from ewoa.contabilidad.tests.test_certificado_retefuente_informe import (
    _params as _params_retefuente,
)
from ewoa.contabilidad.tests.test_certificado_retefuente_informe import (
    _setup_escenario_visual as _setup_retefuente_visual,
)
from ewoa.contabilidad.tests.test_certificado_retefuente_informe import (
    _setup_movimiento_retencion,
)
from ewoa.contabilidad.tests.test_certificado_reteica_informe import URL as URL_RETEICA
from ewoa.contabilidad.tests.test_certificado_reteica_informe import (
    _params as _params_reteica,
)
from ewoa.contabilidad.tests.test_certificado_reteica_informe import (
    _setup_escenario_visual as _setup_reteica_visual,
)
from ewoa.users.tests.factories import UserFactory

EMAIL_DESTINO_DEFAULT = "dosorio@oceanicsa.com"


def _enviar_email_prueba_habilitado() -> bool:
    return os.environ.get("ENVIAR_EMAIL_PRUEBA", "").strip() in ("1", "true", "yes")


def _email_prueba_destino() -> str:
    return (
        os.environ.get("CERTIFICADO_EMAIL_PRUEBA_DESTINO", "").strip()
        or EMAIL_DESTINO_DEFAULT
    )


def _ses_configurado() -> bool:
    from ewoa.common.services.aws_ses_email_service import _ses_configurado as ses_ok

    return ses_ok()


def _asignar_correo_tercero(tercero, email: str) -> None:
    TerceroEmail.objects.filter(tercero=tercero).delete()
    TerceroEmail.objects.create(tercero=tercero, email=email)


def _auth_certificados(api_client, *, retefuente: bool = True, reteica: bool = True):
    user = UserFactory()
    ct = ContentType.objects.get_for_model(DocumentoCt)
    permisos = []
    if retefuente:
        permisos.append(
            Permission.objects.get_or_create(
                codename="certificado_retefuente_generate",
                content_type=ct,
                defaults={"name": "Generar certificado retención fuente"},
            )[0]
        )
    if reteica:
        permisos.append(
            Permission.objects.get_or_create(
                codename="certificado_reteica_generate",
                content_type=ct,
                defaults={"name": "Generar certificado ReteICA"},
            )[0]
        )
    user.user_permissions.add(*permisos)
    api_client.force_authenticate(user=user)
    return user


@pytest.mark.django_db
@pytest.mark.email_prueba
class TestCertificadosEmailPruebaReal:
    """
    Envía 3 correos reales (uno por cada PDF de muestra).

    Ejecutar:
        ENVIAR_EMAIL_PRUEBA=1 docker exec ewoa_testing_local_django \\
            python -m pytest ewoa/contabilidad/tests/test_certificados_email_prueba_real.py -q -s
    """

    @pytest.fixture(autouse=True)
    def _requiere_envio_real(self):
        if not _enviar_email_prueba_habilitado():
            pytest.skip("Defina ENVIAR_EMAIL_PRUEBA=1 para enviar correos reales.")
        if not _ses_configurado():
            pytest.skip(
                "Configure AWS_SES_ACCESS_KEY_ID, AWS_SES_SECRET_ACCESS_KEY, "
                "AWS_SES_REGION y AWS_SES_FROM_EMAIL en el contenedor."
            )

    def test_01_email_retefuente_muestra(self, api_client):
        """certificado_retefuente_muestra.pdf"""
        destino = _email_prueba_destino()
        _auth_certificados(api_client, reteica=False)
        mayor, tercero_a = _setup_retefuente_visual()
        _asignar_correo_tercero(tercero_a, destino)

        response = api_client.get(
            URL_RETEFUENTE,
            _params_retefuente(
                mayor,
                tercero=tercero_a,
                enviar_por_email="true",
                observacion="[1/3] Certificado retefuente — muestra visual",
            ),
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["correos_enviados"] == 1
        assert data["advertencias_correo"] == []
        print(f"[1/3] retefuente_muestra → {destino}")

    def test_02_email_retefuente_todos_terceros(self, api_client):
        """certificado_retefuente_todos_terceros.pdf (un correo, primer certificado)."""
        destino = _email_prueba_destino()
        _auth_certificados(api_client, reteica=False)
        cuenta, tercero = _setup_movimiento_retencion()
        _asignar_correo_tercero(tercero, destino)

        response = api_client.get(
            URL_RETEFUENTE,
            _params_retefuente(
                cuenta,
                tercero=tercero,
                enviar_por_email="true",
                observacion="[2/3] Certificado retefuente — proveedor básico",
            ),
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["correos_enviados"] == 1
        assert data["advertencias_correo"] == []
        print(f"[2/3] retefuente_todos_terceros (1 cert.) → {destino}")

    def test_03_email_reteica_muestra(self, api_client):
        """certificado_reteica_muestra.pdf"""
        destino = _email_prueba_destino()
        _auth_certificados(api_client, retefuente=False)
        mayor, tercero = _setup_reteica_visual()
        _asignar_correo_tercero(tercero, destino)

        response = api_client.get(
            URL_RETEICA,
            {
                **_params_reteica(
                    mayor,
                    tercero=tercero,
                    fecha_inicial="2024-01-01",
                    fecha_final="2024-12-31",
                    enviar_por_email="true",
                    observacion="[3/3] Certificado ReteICA — muestra visual",
                ),
            },
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["correos_enviados"] == 1
        assert data["advertencias_correo"] == []
        print(f"[3/3] reteica_muestra → {destino}")
