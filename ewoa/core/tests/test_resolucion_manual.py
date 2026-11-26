"""Pruebas de integración para el endpoint de guardado manual de resoluciones en el
flujo de habilitación DIAN.

Cubre:
  - Serializer GuardarResolucionManualSerializer
  - Vista GuardarResolucionManualView (API endpoint)
  - Validaciones de entrada (campos requeridos, rango, duplicados)
  - Persistencia en el modelo Resolucion de inventory
  - Permisos (autenticación requerida, empresa asignada)
"""

import datetime

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.models.suscriptor import Suscriptor, SuscriptorEmpresa
from ewoa.core.serializers.habilitacion_dian import GuardarResolucionManualSerializer
from ewoa.inventory.models.resoluciones import Resolucion, TipoResolucionChoices
from ewoa.users.tests.factories import UserFactory

# ============================================================================
# Helpers
# ============================================================================

RESOLUCION_MANUAL_URL = "/api/habilitacion-dian/resoluciones/guardar-manual/"

_SEQ = 1000  # offset para no colisionar con otros tests


def _next_seq():
    global _SEQ
    _SEQ += 1
    return _SEQ


def _ensure_configuracion_db():
    """
    Crea la configuración de BD necesaria para Suscriptor.save().
    """
    for cfg_key, valor in [
        (ConfiguracionGeneralOpciones.DBHost.value, "localhost"),
        (ConfiguracionGeneralOpciones.DBPort.value, "5432"),
    ]:
        ConfiguracionGeneral.objects.get_or_create(
            configuracion=cfg_key, defaults={"valor_texto": valor}
        )


def _make_empresa(nit="900123456", razon_social="Mi Empresa S.A.S."):
    """
    Crea un Suscriptor + SuscriptorEmpresa.
    """
    _ensure_configuracion_db()
    seq = _next_seq()
    suscriptor = Suscriptor.objects.create(
        subdominio=f"restest{seq}",
        bd_host="localhost",
        bd_schema=f"test_res_schema_{seq}",
        bd_password_user="test_pass",
        bd_port="5432",
        bd_user_name=f"test_res_user_{seq}",
        identificacion=f"RES{seq:09d}",
        nombre=f"Suscriptor Res Test {seq}",
        email=f"suscriptor_res_{seq}@test.com",
    )
    empresa = SuscriptorEmpresa.objects.create(
        suscriptor=suscriptor,
        es_empresa_principal=True,
        nit=nit,
        razon_social=razon_social,
        email=f"empresa_res_{seq}@test.com",
    )
    return empresa


def _make_user_with_empresa(nit="900123456", razon_social="Mi Empresa S.A.S."):
    """
    Crea un usuario con empresa asignada.
    """
    empresa = _make_empresa(nit=nit, razon_social=razon_social)
    user = UserFactory(empresa=empresa)
    return user, empresa


def _auth_client(user):
    """
    Retorna un APIClient autenticado.
    """
    client = APIClient()
    client.force_authenticate(user=user)
    return client


_FACLATAM_PAYLOAD = {"tipo_documento_id": 1, "bodega_id": 1}


def _faclatam_fk_ids():
    from ewoa.inventory.models.bodega import Bodega
    from ewoa.inventory.models.tipo_documento import TipoDocumento
    from ewoa.inventory.tests.factories import BodegaFactory, TipoDocumentoFactory

    bodega = Bodega.objects.first() or BodegaFactory()
    tipo = TipoDocumento.objects.first() or TipoDocumentoFactory(activo=True)
    return tipo.id, bodega.id


def _valid_payload(**overrides):
    """
    Retorna un payload válido para guardar resolución manual.
    """
    tipo_id, bodega_id = _faclatam_fk_ids()
    data = {
        "numero_resolucion": f"18764{_next_seq():010d}",
        "prefijo": "SETP",
        "numero_inicial": 1,
        "numero_final": 5000000,
        "fecha_expedicion": "2025-01-15",
        "vigencia_meses": 18,
        "clave_tecnica": "fc8eac422eba16e22ffd8c6f94b3f40a6e38162c",
        "fecha_hasta": "2026-07-15",
        "tipo_documento_id": tipo_id,
        "bodega_id": bodega_id,
    }
    data.update(overrides)
    return data


# ============================================================================
# Tests del Serializer
# ============================================================================


class TestGuardarResolucionManualSerializer:
    """
    Tests unitarios del serializer.
    """

    def test_datos_validos_completos(self):
        data = {
            "numero_resolucion": "18764020012345",
            "prefijo": "SETP",
            "numero_inicial": 1,
            "numero_final": 5000000,
            "fecha_expedicion": "2025-01-15",
            "vigencia_meses": 18,
            "clave_tecnica": "fc8eac422eba16e22ffd8c6f94b3f40a6e38162c",
            "fecha_hasta": "2026-07-15",
            **_FACLATAM_PAYLOAD,
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert s.is_valid(), s.errors
        assert s.validated_data["numero_resolucion"] == "18764020012345"
        assert s.validated_data["numero_inicial"] == 1
        assert s.validated_data["numero_final"] == 5000000
        assert s.validated_data["fecha_expedicion"] == datetime.date(2025, 1, 15)
        assert s.validated_data["vigencia_meses"] == 18
        assert (
            s.validated_data["clave_tecnica"]
            == "fc8eac422eba16e22ffd8c6f94b3f40a6e38162c"
        )
        assert s.validated_data["fecha_hasta"] == datetime.date(2026, 7, 15)

    def test_datos_validos_minimos(self):
        """
        Solo campos obligatorios.
        """
        data = {
            "numero_resolucion": "RES001",
            "prefijo": "A",
            "numero_inicial": 0,
            "numero_final": 100,
            "fecha_expedicion": "2025-06-01",
            **_FACLATAM_PAYLOAD,
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert s.is_valid(), s.errors
        assert s.validated_data["vigencia_meses"] == 0
        assert s.validated_data["clave_tecnica"] == ""
        assert s.validated_data["fecha_hasta"] is None

    def test_falta_tipo_documento_o_bodega(self):
        data = {
            "numero_resolucion": "RES001",
            "prefijo": "A",
            "numero_inicial": 0,
            "numero_final": 100,
            "fecha_expedicion": "2025-06-01",
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert not s.is_valid()
        assert "tipo_documento_id" in s.errors
        assert "bodega_id" in s.errors

    def test_falta_numero_resolucion(self):
        data = {
            "prefijo": "SETP",
            "numero_inicial": 1,
            "numero_final": 100,
            "fecha_expedicion": "2025-01-15",
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert not s.is_valid()
        assert "numero_resolucion" in s.errors

    def test_falta_prefijo(self):
        data = {
            "numero_resolucion": "RES001",
            "numero_inicial": 1,
            "numero_final": 100,
            "fecha_expedicion": "2025-01-15",
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert not s.is_valid()
        assert "prefijo" in s.errors

    def test_prefijo_demasiado_largo(self):
        data = {
            "numero_resolucion": "RES001",
            "prefijo": "ABCDEF",  # max 5
            "numero_inicial": 1,
            "numero_final": 100,
            "fecha_expedicion": "2025-01-15",
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert not s.is_valid()
        assert "prefijo" in s.errors

    def test_numero_final_menor_que_inicial(self):
        data = {
            "numero_resolucion": "RES001",
            "prefijo": "SETP",
            "numero_inicial": 5000,
            "numero_final": 100,
            "fecha_expedicion": "2025-01-15",
            **_FACLATAM_PAYLOAD,
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert not s.is_valid()
        assert "numero_final" in s.errors

    def test_numero_inicial_negativo(self):
        data = {
            "numero_resolucion": "RES001",
            "prefijo": "SETP",
            "numero_inicial": -1,
            "numero_final": 100,
            "fecha_expedicion": "2025-01-15",
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert not s.is_valid()
        assert "numero_inicial" in s.errors

    def test_fecha_expedicion_invalida(self):
        data = {
            "numero_resolucion": "RES001",
            "prefijo": "SETP",
            "numero_inicial": 1,
            "numero_final": 100,
            "fecha_expedicion": "no-es-fecha",
        }
        s = GuardarResolucionManualSerializer(data=data)
        assert not s.is_valid()
        assert "fecha_expedicion" in s.errors


# ============================================================================
# Tests de integración — endpoint API
# ============================================================================


@pytest.mark.django_db
class TestGuardarResolucionManualView:
    """
    Tests de integración del endpoint POST guardar-manual.
    """

    @pytest.fixture(autouse=True)
    def _stub_faclatam_fks(self, mocker):
        from ewoa.inventory.models.bodega import Bodega
        from ewoa.inventory.models.tipo_documento import TipoDocumento
        from ewoa.inventory.tests.factories import BodegaFactory

        mocker.patch(
            "ewoa.core.views.habilitacion_dian.resolucion_manual._db_tenant_empresa",
            return_value="default",
        )
        bodega = Bodega.objects.first() or BodegaFactory()
        tipo = TipoDocumento.objects.first()
        if not tipo:
            pytest.skip("BD de test sin tipos de documento")
        mocker.patch(
            "ewoa.core.views.habilitacion_dian.resolucion_manual."
            "_tipo_y_bodega_habilitacion_desde_payload",
            return_value=(tipo, bodega),
        )
        mocker.patch(
            "ewoa.core.views.habilitacion_dian.resolucion_manual."
            "_faclatam_registro_tras_resolucion_habilitacion",
            return_value={"estado": "encolado", "message": "ok"},
        )

    def test_guardar_resolucion_exitoso(self):
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        payload = _valid_payload()

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Resolución guardada exitosamente."
        assert len(data["resoluciones"]) == 1
        assert (
            data["resoluciones"][0]["numero_resolucion"] == payload["numero_resolucion"]
        )
        assert data["resoluciones"][0]["prefijo"] == "SETP"
        assert "resolucion_id" in data

        # Verificar que se persistió en BD
        res = Resolucion.objects.get(pk=data["resolucion_id"])
        assert res.numero_resolucion == payload["numero_resolucion"]
        assert res.prefijo_facturacion == "SETP"
        assert res.factura_inicial == 1
        assert res.factura_final == 5000000
        assert res.vigencia == 18
        assert res.tipo == TipoResolucionChoices.HABILITACIÓN

    def test_guardar_solo_campos_obligatorios(self):
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        tipo_id, bodega_id = _faclatam_fk_ids()
        payload = {
            "numero_resolucion": f"MIN{_next_seq():010d}",
            "prefijo": "A",
            "numero_inicial": 0,
            "numero_final": 100,
            "fecha_expedicion": "2025-06-01",
            "tipo_documento_id": tipo_id,
            "bodega_id": bodega_id,
        }

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["success"] is True

        res = Resolucion.objects.get(pk=data["resolucion_id"])
        assert res.vigencia == 0
        assert res.clave_tecnica == ""

    def test_rechaza_sin_autenticacion(self):
        client = APIClient()
        payload = _valid_payload()

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    def test_rechaza_usuario_sin_empresa(self):
        user = UserFactory(empresa=None)
        client = _auth_client(user)
        payload = _valid_payload()

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert data["success"] is False
        assert "empresa" in data["message"].lower()

    def test_rechaza_datos_invalidos(self):
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        payload = {"numero_resolucion": ""}  # faltan campos

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert data["success"] is False
        assert "errors" in data

    def test_rechaza_numero_final_menor_que_inicial(self):
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        payload = _valid_payload(numero_inicial=5000, numero_final=100)

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_rechaza_resolucion_duplicada(self):
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        numero = f"DUP{_next_seq():010d}"

        # Crear la primera
        payload1 = _valid_payload(numero_resolucion=numero)
        response1 = client.post(RESOLUCION_MANUAL_URL, payload1, format="json")
        assert response1.status_code == status.HTTP_201_CREATED

        # Intentar crear duplicada
        payload2 = _valid_payload(numero_resolucion=numero)
        response2 = client.post(RESOLUCION_MANUAL_URL, payload2, format="json")

        assert response2.status_code == status.HTTP_409_CONFLICT
        data = response2.json()
        assert data["success"] is False
        assert "ya existe" in data["message"].lower()

    def test_resolucion_se_crea_como_habilitacion(self):
        """
        Verifica que la resolución se crea con tipo HABILITACIÓN.
        """
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        payload = _valid_payload()

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        res = Resolucion.objects.get(pk=response.json()["resolucion_id"])
        assert res.tipo == TipoResolucionChoices.HABILITACIÓN

    def test_tipo_documento_y_bodega_quedan_asignados(self):
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        payload = _valid_payload()

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        res = Resolucion.objects.get(pk=response.json()["resolucion_id"])
        assert res.tipo_documento_id is not None
        assert res.bodega_id is not None

    def test_respuesta_contiene_formato_frontend(self):
        """
        La respuesta debe tener el formato que espera el frontend.
        """
        user, empresa = _make_user_with_empresa()
        client = _auth_client(user)
        payload = _valid_payload(
            numero_resolucion=f"FMT{_next_seq():010d}",
            prefijo="TEST",
            numero_inicial=10,
            numero_final=9999,
            fecha_expedicion="2025-03-20",
            vigencia_meses=12,
            clave_tecnica="abc123def456",
            fecha_hasta="2026-03-20",
        )

        response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        r = data["resoluciones"][0]
        assert r["numero_resolucion"] == payload["numero_resolucion"]
        assert r["prefijo"] == "TEST"
        assert r["numero_inicial"] == "10"
        assert r["numero_final"] == "9999"
        assert r["fecha_expedicion"] == "2025-03-20"
        assert r["vigencia_meses"] == "12"
        assert r["clave_tecnica"] == "abc123def456"
        assert r["fecha_hasta"] == "2026-03-20"
