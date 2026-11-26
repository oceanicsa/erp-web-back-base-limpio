"""
Pruebas de integración para el flujo completo de subida y validación
de certificados digitales en la habilitación DIAN.

Cubre:
  - Modelo CertificadoDigital (cifrado Fernet, propiedades, desactivar_otros)
  - Vista HabilitacionDianCertificadoViewSet @action subir (API endpoint)
  - Serializer SubirCertificadoManualSerializer
  - Validación cruzada empresa ↔ certificado (NIT y razón social)
  - UserSerializer (empresa como objeto con nit y razón_social)
  - Endpoint /users/me/ para refresh de datos de usuario
"""

import datetime
import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.core.models.suscriptor import Suscriptor, SuscriptorEmpresa
from ewoa.core.serializers.habilitacion_dian import SubirCertificadoManualSerializer
from ewoa.core.views.habilitacion_dian import (
    _normalizar_nit,
    _normalizar_texto,
    validar_certificado_contra_empresa,
)
from ewoa.inventory.models.certificado_digital import CertificadoDigital
from ewoa.users.tests.factories import UserFactory


def _run_multiten_admin_default_tests() -> bool:
    """Vistas/serializers que consultan admin como multitenant sobre el alias ``default``."""
    return os.environ.get("RUN_MULTITEN_ADMIN_DEFAULT_TESTS", "").lower() in (
        "1",
        "true",
        "yes",
    )


# ============================================================================
# Helpers
# ============================================================================

CERT_UPLOAD_URL = "/api/inventario/habilitacion-dian/certificado/subir/"
USER_ME_URL = "/api/users/me/"

_SEQ = 0


def _next_seq():
    global _SEQ
    _SEQ += 1
    return _SEQ


def _dummy_pfx_bytes():
    """Retorna bytes falsos para simular un .pfx (no es un PKCS#12 real)."""
    return b"\x00\x01\x02\x03" * 100


def _uploaded_pfx(name="certificado.pfx", content=None):
    """Crea un SimpleUploadedFile simulando un .pfx."""
    return SimpleUploadedFile(
        name=name,
        content=content or _dummy_pfx_bytes(),
        content_type="application/x-pkcs12",
    )


def _fake_empresa(
    nit="900123456", razon_social="Mi Empresa S.A.S.", tipo_persona="natural"
):
    """SimpleNamespace que simula un objeto empresa (sin BD) para tests de lógica pura."""
    return SimpleNamespace(
        nit=nit, razon_social=razon_social, tipo_persona=tipo_persona
    )


def _make_empresa(nit="900123456", razon_social="Mi Empresa S.A.S."):
    """
    Crea un Suscriptor + SuscriptorEmpresa evitando señales que intentan crear BD de empresa.
    """
    seq = _next_seq()
    suscriptor = Suscriptor(
        subdominio=f"testcert{seq}",
        bd_host="localhost",
        bd_schema=f"test_cert_schema_{seq}",
        bd_password_user="test_pass",
        bd_port="5432",
        bd_user_name=f"test_cert_user_{seq}",
        identificacion=f"SUB{seq:09d}",
        nombre=f"Suscriptor Test {seq}",
        email=f"suscriptor_{seq}@test.com",
    )
    Suscriptor.objects.bulk_create([suscriptor])
    empresa = SuscriptorEmpresa(
        suscriptor=suscriptor,
        es_empresa_principal=True,
        nit=nit,
        razon_social=razon_social,
        email=f"empresa_{seq}@test.com",
        bd_host="localhost",
        bd_schema=f"s{nit}{datetime.date.today().strftime('%Y%m%d')}",
        bd_port="5432",
    )
    SuscriptorEmpresa.objects.bulk_create([empresa])
    return empresa


def _make_user_with_empresa(nit="900123456", razon_social="Mi Empresa S.A.S."):
    """Crea un usuario con empresa asignada."""
    empresa = _make_empresa(nit=nit, razon_social=razon_social)
    user = UserFactory(empresa=empresa)
    return user, empresa


def _auth_client(user):
    """Retorna un APIClient autenticado con force_authenticate."""
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _payload_subida_exitosa(**extra):
    """Payload mínimo válido para subida exitosa (incluye software Faclatam)."""
    data = {
        "password": "mi_password",
        "nit_certificado": "900123456",
        "emitido_para": "Mi Empresa S.A.S.",
        "software_id": "soft-test-id",
        "software_pin": "123456",
    }
    data.update(extra)
    return data


# ============================================================================
# Tests de helpers de normalización (no requieren BD)
# ============================================================================


class TestNormalizarNit:
    """Tests para la función _normalizar_nit."""

    def test_nit_limpio(self):
        assert _normalizar_nit("900123456") == "900123456"

    def test_nit_con_dv(self):
        assert _normalizar_nit("900123456-7") == "900123456"

    def test_nit_con_puntos_y_dv(self):
        assert _normalizar_nit("900.123.456-7") == "900123456"

    def test_nit_con_espacios(self):
        assert _normalizar_nit(" 900123456 ") == "900123456"

    def test_nit_con_guiones(self):
        assert _normalizar_nit("900-123-456") == "900123456"

    def test_nit_vacio(self):
        assert _normalizar_nit("") == ""

    def test_nit_none(self):
        assert _normalizar_nit(None) == ""

    def test_nit_complejo(self):
        assert _normalizar_nit(" 900.123.456-7 ") == "900123456"


class TestNormalizarTexto:
    """Tests para la función _normalizar_texto."""

    def test_texto_simple(self):
        assert _normalizar_texto("Empresa") == "empresa"

    def test_texto_con_tildes(self):
        assert _normalizar_texto("Compañía Española") == "compania espanola"

    def test_texto_con_espacios(self):
        assert _normalizar_texto("  Mi Empresa  ") == "mi empresa"

    def test_texto_vacio(self):
        assert _normalizar_texto("") == ""

    def test_texto_none(self):
        assert _normalizar_texto(None) == ""

    def test_texto_mayusculas(self):
        assert (
            _normalizar_texto("EMPRESA DE PRUEBA S.A.S.") == "empresa de prueba s.a.s."
        )


# ============================================================================
# Tests de validación cruzada empresa ↔ certificado (lógica pura, sin BD)
# ============================================================================


class TestValidarCertificadoContraEmpresa:
    """Tests para validar_certificado_contra_empresa (usa SimpleNamespace)."""

    def test_nit_coincide_exacto(self):
        empresa = _fake_empresa(nit="900123456")
        data = {"nit_certificado": "900123456", "emitido_para": "", "subject": ""}
        resultado = validar_certificado_contra_empresa(empresa, data)

        assert resultado["es_valido"] is True
        assert resultado["detalle"]["nit"]["coincide"] is True
        assert len(resultado["coincidencias"]) >= 1

    def test_nit_coincide_con_dv(self):
        empresa = _fake_empresa(nit="900123456")
        data = {"nit_certificado": "900123456-7", "emitido_para": "", "subject": ""}
        resultado = validar_certificado_contra_empresa(empresa, data)

        assert resultado["es_valido"] is True
        assert resultado["detalle"]["nit"]["coincide"] is True

    def test_nit_juridica_certificado_con_dv_sin_guion(self):
        empresa = _fake_empresa(nit="902037546", tipo_persona="juridica")
        data = {"nit_certificado": "9020375461", "emitido_para": "", "subject": ""}
        resultado = validar_certificado_contra_empresa(empresa, data)

        assert resultado["es_valido"] is True
        assert resultado["detalle"]["nit"]["coincide"] is True

    def test_razon_social_sin_puntos_en_certificado(self):
        empresa = _fake_empresa(
            nit="902037546",
            razon_social="EZG INVERSIONES S.A.S.",
            tipo_persona="juridica",
        )
        data = {
            "nit_certificado": "9020375461",
            "emitido_para": "EZG INVERSIONES SAS",
            "subject": "",
        }
        resultado = validar_certificado_contra_empresa(empresa, data)

        assert resultado["detalle"]["razon_social"]["coincide"] is True

    def test_nit_no_coincide(self):
        empresa = _fake_empresa(nit="900123456")
        data = {"nit_certificado": "800999888", "emitido_para": "", "subject": ""}
        resultado = validar_certificado_contra_empresa(empresa, data)

        assert resultado["es_valido"] is False
        assert resultado["detalle"]["nit"]["coincide"] is False
        assert len(resultado["advertencias"]) >= 1

    def test_nit_vacio_en_certificado(self):
        empresa = _fake_empresa(nit="900123456")
        data = {"nit_certificado": "", "emitido_para": "", "subject": ""}
        resultado = validar_certificado_contra_empresa(empresa, data)

        assert resultado["detalle"]["nit"]["coincide"] is None
        assert any("No se pudo extraer" in a for a in resultado["advertencias"])

    def test_razon_social_coincide_en_emitido_para(self):
        empresa = _fake_empresa(nit="900123456", razon_social="Mi Empresa S.A.S.")
        data = {
            "nit_certificado": "900123456",
            "emitido_para": "MI EMPRESA S.A.S.",
            "subject": "",
        }
        resultado = validar_certificado_contra_empresa(empresa, data)

        assert resultado["detalle"]["razon_social"]["coincide"] is True
        assert any("razón social" in c.lower() for c in resultado["coincidencias"])

    def test_razon_social_coincide_parcial(self):
        empresa = _fake_empresa(nit="900123456", razon_social="Mi Empresa")
        data = {
            "nit_certificado": "900123456",
            "emitido_para": "MI EMPRESA S.A.S. - Sede Principal",
            "subject": "",
        }
        resultado = validar_certificado_contra_empresa(empresa, data)
        assert resultado["detalle"]["razon_social"]["coincide"] is True

    def test_razon_social_no_coincide(self):
        empresa = _fake_empresa(nit="900123456", razon_social="Mi Empresa S.A.S.")
        data = {
            "nit_certificado": "900123456",
            "emitido_para": "Otra Empresa Totalmente Diferente",
            "subject": "",
        }
        resultado = validar_certificado_contra_empresa(empresa, data)
        assert resultado["detalle"]["razon_social"]["coincide"] is False

    def test_razon_social_fallback_subject(self):
        empresa = _fake_empresa(nit="900123456", razon_social="Mi Empresa")
        data = {
            "nit_certificado": "900123456",
            "emitido_para": "Algo Diferente",
            "subject": "CN=Certificado,O=Mi Empresa S.A.S.,C=CO",
        }
        resultado = validar_certificado_contra_empresa(empresa, data)
        assert resultado["detalle"]["razon_social"]["coincide"] is True


# ============================================================================
# Tests del modelo CertificadoDigital (requieren BD)
# ============================================================================


@pytest.mark.django_db
class TestCertificadoDigitalModel:
    """Tests para el modelo CertificadoDigital."""

    def _create_cert(self, empresa=None, **kwargs):
        """Helper para crear un CertificadoDigital (campos tabla inc_certificado_digital)."""
        cert = CertificadoDigital(
            vigencia_desde=kwargs.get("vigencia_desde", datetime.date(2024, 1, 1)),
            vigencia_hasta=kwargs.get(
                "vigencia_hasta",
                datetime.date.today() + datetime.timedelta(days=365),
            ),
            emitido_por_nit=kwargs.get("emitido_por_nit", "900123456")[:20],
            emitido_por_nombre=kwargs.get("emitido_por_nombre", "Empresa Test S.A.S.")[
                :150
            ],
            emitido_por_serial=kwargs.get("emitido_por_serial", "12345678901234")[:50],
            activo=True,
        )
        cert.set_archivo(_dummy_pfx_bytes())
        cert.set_password("mi_password_segura")
        cert.save()
        return cert

    def test_cifrado_y_descifrado_archivo(self):
        """El archivo se cifra y descifra correctamente con Fernet."""
        cert = self._create_cert()

        raw = cert.archivo
        if isinstance(raw, memoryview):
            raw = bytes(raw)
        assert raw != _dummy_pfx_bytes()

        descifrado = cert.get_archivo()
        assert descifrado == _dummy_pfx_bytes()

    def test_cifrado_y_descifrado_password(self):
        """La contraseña (clave) se cifra y descifra correctamente con Fernet."""
        cert = self._create_cert()

        assert cert.clave != "mi_password_segura"
        assert cert.get_password() == "mi_password_segura"

    def test_vigente_certificado_futuro(self):
        """Un certificado con vigencia_hasta en el futuro está vigente."""
        cert = self._create_cert(
            vigencia_hasta=datetime.date.today() + datetime.timedelta(days=30),
        )
        assert cert.vigente is True

    def test_no_vigente_certificado_expirado(self):
        """Un certificado con vigencia_hasta en el pasado no está vigente."""
        cert = self._create_cert(
            vigencia_hasta=datetime.date.today() - datetime.timedelta(days=1),
        )
        assert cert.vigente is False

    def test_dias_restantes(self):
        """dias_restantes retorna un número positivo si el cert está vigente."""
        vigencia = timezone.localdate() + datetime.timedelta(days=100)
        cert = self._create_cert(vigencia_hasta=vigencia)
        assert cert.dias_restantes == 100

    def test_dias_restantes_expirado(self):
        """dias_restantes retorna 0 si el certificado ya venció."""
        cert = self._create_cert(
            vigencia_hasta=datetime.date.today() - datetime.timedelta(days=10),
        )
        assert cert.dias_restantes == 0

    def test_desactivar_otros(self):
        """desactivar_otros desactiva los demás certificados activos en la misma BD."""
        cert1 = self._create_cert()
        assert cert1.activo is True

        cert2 = self._create_cert()
        cert2.desactivar_otros()

        cert1.refresh_from_db()
        assert cert1.activo is False
        assert cert2.activo is True

    def test_desactivar_otros_solo_otros_en_misma_bd(self):
        """desactivar_otros desactiva todos los demás activos en la misma BD."""
        cert1 = self._create_cert()
        cert2 = self._create_cert()
        cert2.desactivar_otros()

        cert1.refresh_from_db()
        assert cert1.activo is False
        assert cert2.activo is True

    def test_str_representation(self):
        """__str__ retorna una representación legible."""
        cert = self._create_cert(emitido_por_nombre="ACME Corp")
        assert "ACME Corp" in str(cert)

    def test_vigente_sin_fecha(self):
        """Si vigencia_hasta es None, vigente retorna False."""
        cert = self._create_cert(vigencia_hasta=None)
        assert cert.vigente is False
        assert cert.dias_restantes == 0


# ============================================================================
# Tests del serializer SubirCertificadoManualSerializer (no requieren BD)
# ============================================================================


class TestSubirCertificadoManualSerializer:
    """Tests para SubirCertificadoManualSerializer."""

    def test_archivo_valido_pfx(self):
        """Acepta archivos .pfx."""
        archivo = _uploaded_pfx("cert.pfx")
        data = {"archivo": archivo, "password": "test123"}
        serializer = SubirCertificadoManualSerializer(data=data)
        assert serializer.is_valid(), serializer.errors

    def test_archivo_valido_p12(self):
        """Acepta archivos .p12."""
        archivo = _uploaded_pfx("cert.p12")
        data = {"archivo": archivo, "password": "test123"}
        serializer = SubirCertificadoManualSerializer(data=data)
        assert serializer.is_valid(), serializer.errors

    def test_archivo_extension_invalida(self):
        """Rechaza archivos con extensión no permitida."""
        archivo = SimpleUploadedFile(
            "cert.txt", b"contenido", content_type="text/plain"
        )
        data = {"archivo": archivo, "password": "test123"}
        serializer = SubirCertificadoManualSerializer(data=data)
        assert not serializer.is_valid()
        assert "archivo" in serializer.errors

    def test_archivo_demasiado_grande(self):
        """Rechaza archivos mayores a 5 MB."""
        big_content = b"\x00" * (6 * 1024 * 1024)  # 6 MB
        archivo = SimpleUploadedFile(
            "big.pfx", big_content, content_type="application/x-pkcs12"
        )
        data = {"archivo": archivo, "password": "test123"}
        serializer = SubirCertificadoManualSerializer(data=data)
        assert not serializer.is_valid()
        assert "archivo" in serializer.errors

    def test_password_requerido(self):
        """El password es obligatorio."""
        archivo = _uploaded_pfx()
        data = {"archivo": archivo}
        serializer = SubirCertificadoManualSerializer(data=data)
        assert not serializer.is_valid()
        assert "password" in serializer.errors

    def test_metadatos_opcionales(self):
        """Los metadatos del certificado son opcionales."""
        archivo = _uploaded_pfx()
        data = {
            "archivo": archivo,
            "password": "test123",
            "subject": "CN=Test",
            "nit_certificado": "900123456",
            "emitido_para": "Empresa Test",
        }
        serializer = SubirCertificadoManualSerializer(data=data)
        assert serializer.is_valid(), serializer.errors
        assert serializer.validated_data["nit_certificado"] == "900123456"


# ============================================================================
# Tests de la API (endpoint de subida — requieren BD)
# ============================================================================


@pytest.mark.django_db
class TestSubirCertificadoManualAPI:
    """Tests de integración para el endpoint POST /api/inventario/habilitacion-dian/certificado/subir/."""

    @pytest.fixture(autouse=True)
    def _mock_company_db_calls(self):
        """Evita conexiones reales a aliases dinámicos de empresa durante pruebas API."""
        with (
            patch(
                "ewoa.core.services.company_db_resolver.get_company_db_name",
                return_value="default",
            ),
            patch(
                "ewoa.core.services.certificado_digital_service.encolar_setup_habilitacion_certificado",
                return_value=None,
            ),
            patch(
                "ewoa.core.services.certificado_digital_service.TransaccionPago.objects.using"
            ) as mock_using_transaccion,
        ):
            mock_using_transaccion.return_value.filter.return_value.order_by.return_value.first.return_value = (
                None
            )
            yield

    def test_no_autenticado_401(self):
        """Un usuario no autenticado recibe 401."""
        client = APIClient()
        response = client.post(CERT_UPLOAD_URL, {}, format="multipart")
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    def test_sin_empresa_400(self):
        """Un usuario sin empresa asignada recibe 400."""
        user = UserFactory(empresa=None)
        client = _auth_client(user)
        archivo = _uploaded_pfx()
        response = client.post(
            CERT_UPLOAD_URL,
            {"archivo": archivo, "password": "test123"},
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        message = str(response.data.get("message", "")).lower()
        if not message and response.data.get("errors"):
            message = str(response.data["errors"][0].get("message", "")).lower()
        assert "empresa" in message

    def test_subida_exitosa_nit_coincide(self):
        """Subida exitosa cuando el NIT del certificado coincide con la empresa."""
        user, empresa = _make_user_with_empresa(nit="900123456")
        client = _auth_client(user)

        archivo = _uploaded_pfx()
        response = client.post(
            CERT_UPLOAD_URL,
            {
                "archivo": archivo,
                **_payload_subida_exitosa(
                    emitido_por="CA Certificadora",
                    subject="CN=Mi Empresa S.A.S.,2.5.4.5=900123456,C=CO",
                    issuer="CN=CA Certificadora,C=CO",
                    serial="1234567890",
                    valido_desde="2024-01-01",
                    valido_hasta="2026-12-31",
                    tiene_clave_privada=True,
                ),
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert "message" in response.data
        data = response.data["data"]
        assert data["certificado_id"] is not None
        assert data["emitido_por_nit"] == "900123456"
        assert "validacion_empresa" in data
        assert data["validacion_empresa"]["es_valido"] is True

        # Verificar que se guardó en BD
        cert = CertificadoDigital.objects.get(pk=data["certificado_id"])
        assert cert.emitido_por_nit == "900123456"
        assert cert.activo is True
        assert cert.get_password() == "mi_password"

    def test_subida_omitir_faclatam_sin_software(self):
        """Ruta nueva: guarda certificado sin ID/PIN ni encolar Faclatam."""
        user, empresa = _make_user_with_empresa(nit="900123456")
        client = _auth_client(user)

        with patch(
            "ewoa.core.services.certificado_digital_service."
            "encolar_setup_habilitacion_certificado"
        ) as mock_encolar:
            archivo = _uploaded_pfx()
            response = client.post(
                CERT_UPLOAD_URL,
                {
                    "archivo": archivo,
                    "password": "mi_password",
                    "nit_certificado": "900123456",
                    "emitido_para": "Mi Empresa S.A.S.",
                    "omitir_faclatam": "true",
                },
                format="multipart",
            )
        assert response.status_code == status.HTTP_201_CREATED
        mock_encolar.assert_not_called()
        cert = CertificadoDigital.objects.get(
            pk=response.data["data"]["certificado_id"]
        )
        assert cert.activo is True

    def test_subida_rechazada_nit_no_coincide(self):
        """La subida se rechaza si el NIT del certificado no coincide con la empresa."""
        user, empresa = _make_user_with_empresa(nit="900123456")
        client = _auth_client(user)

        archivo = _uploaded_pfx()
        response = client.post(
            CERT_UPLOAD_URL,
            {
                "archivo": archivo,
                "password": "mi_password",
                "nit_certificado": "800999888",
                "emitido_para": "Otra Empresa",
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        response_str = str(response.data).lower()
        assert "nit" in response_str

        # No se debe haber creado ningún certificado con esta petición rechazada
        assert not CertificadoDigital.objects.filter(
            emitido_por_nit="800999888"
        ).exists()

    def test_subida_nit_con_dv_coincide(self):
        """Un NIT con dígito de verificación en el certificado coincide correctamente."""
        user, empresa = _make_user_with_empresa(nit="900123456")
        client = _auth_client(user)

        archivo = _uploaded_pfx()
        response = client.post(
            CERT_UPLOAD_URL,
            {
                "archivo": archivo,
                **_payload_subida_exitosa(
                    password="test",
                    nit_certificado="900.123.456-7",
                ),
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["data"]["validacion_empresa"]["es_valido"] is True

    def test_datos_invalidos_sin_archivo(self):
        """Si no se envía el archivo, retorna 400 con errores de validación."""
        user, _ = _make_user_with_empresa()
        client = _auth_client(user)

        response = client.post(
            CERT_UPLOAD_URL,
            {"password": "test123"},
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "archivo" in response.data

    def test_extension_invalida_en_api(self):
        """La API rechaza un archivo con extensión no válida."""
        user, _ = _make_user_with_empresa()
        client = _auth_client(user)

        archivo = SimpleUploadedFile("cert.txt", b"fake", content_type="text/plain")
        response = client.post(
            CERT_UPLOAD_URL,
            {"archivo": archivo, "password": "test"},
            format="multipart",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_segundo_certificado_desactiva_primero(self):
        """Al subir un segundo certificado, el primero se desactiva."""
        user, empresa = _make_user_with_empresa(nit="900123456")
        client = _auth_client(user)

        # Subir primero
        archivo1 = _uploaded_pfx("cert1.pfx")
        resp1 = client.post(
            CERT_UPLOAD_URL,
            {
                "archivo": archivo1,
                **_payload_subida_exitosa(password="pass1"),
            },
            format="multipart",
        )
        assert resp1.status_code == status.HTTP_201_CREATED
        cert1_id = resp1.data["data"]["certificado_id"]

        # Subir segundo
        archivo2 = _uploaded_pfx("cert2.pfx")
        resp2 = client.post(
            CERT_UPLOAD_URL,
            {
                "archivo": archivo2,
                **_payload_subida_exitosa(password="pass2"),
            },
            format="multipart",
        )
        assert resp2.status_code == status.HTTP_201_CREATED
        cert2_id = resp2.data["data"]["certificado_id"]

        # Verificar que el primero está inactivo y el segundo activo
        cert1 = CertificadoDigital.objects.get(pk=cert1_id)
        cert2 = CertificadoDigital.objects.get(pk=cert2_id)
        assert cert1.activo is False
        assert cert2.activo is True

    def test_respuesta_incluye_datos_certificado(self):
        """La respuesta exitosa incluye todos los datos del certificado."""
        user, _ = _make_user_with_empresa(nit="900123456")
        client = _auth_client(user)

        archivo = _uploaded_pfx()
        response = client.post(
            CERT_UPLOAD_URL,
            {
                "archivo": archivo,
                **_payload_subida_exitosa(
                    password="pass",
                    emitido_para="Empresa Test",
                    emitido_por="Certicámara",
                    valido_hasta="2026-12-31",
                ),
            },
            format="multipart",
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.data["data"]
        assert "certificado_id" in data
        assert "emitido_por_nit" in data
        assert "emitido_por_nombre" in data
        assert "vigencia_hasta" in data
        assert "vigente" in data
        assert "dias_restantes" in data
        assert "validacion_empresa" in data


# ============================================================================
# Tests del endpoint /users/me/ (empresa como objeto con NIT — requieren BD)
# ============================================================================


@pytest.mark.django_db
class TestUserMeEndpoint:
    """Tests para validar que /users/me/ retorna la empresa como objeto."""

    @pytest.fixture(autouse=True)
    def _mock_company_db_calls(self):
        """Fuerza uso de default para evitar aliases dinámicos en entorno de pruebas."""
        with patch(
            "ewoa.core.services.company_db_resolver.get_company_db_name",
            return_value="default",
        ):
            yield

    @pytest.mark.multiten_admin_default
    def test_me_retorna_empresa_como_objeto(self):
        """La respuesta de /users/me/ retorna empresa como {id, nit, razon_social}."""
        if not _run_multiten_admin_default_tests():
            pytest.skip(
                "Omitido por defecto: con empresa, /users/me/ consulta plan y folios vía admin "
                "sobre la BD default (multitenant). Con stack `docker compose -f testing.local.yml up` "
                "y esquema admin alineado, ejecute con RUN_MULTITEN_ADMIN_DEFAULT_TESTS=1."
            )
        empresa = _make_empresa(nit="900111222", razon_social="Test Corp S.A.S.")
        user = UserFactory(empresa=empresa)
        client = _auth_client(user)

        response = client.get(USER_ME_URL)
        assert response.status_code == status.HTTP_200_OK
        assert isinstance(response.data["empresa"], dict)
        assert response.data["empresa"]["nit"] == "900111222"
        assert response.data["empresa"]["razon_social"] == "Test Corp S.A.S."
        assert "id" in response.data["empresa"]

    def test_me_sin_empresa_retorna_null(self):
        """Si el usuario no tiene empresa, empresa es null."""
        user = UserFactory(empresa=None)
        client = _auth_client(user)

        response = client.get(USER_ME_URL)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["empresa"] is None

    def test_me_no_autenticado(self):
        """Un usuario no autenticado recibe 401 o 403."""
        client = APIClient()
        response = client.get(USER_ME_URL)
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )
