"""Pruebas unitarias — PUT documentos contables (documentos-ct)."""

from uuid import uuid4

import pytest

from ewoa.audit.models import LogEntry
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtPermissionError
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import DocumentoCtFactory, TipoComprobanteFactory
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/documentos-ct/"


def _entorno_base(*, anio=2024, mes=6, prefijo="B01"):
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo=prefijo)
    tipo = TipoComprobanteFactory(activo=True)
    return bodega, tipo


def _payload_update(bodega, **overrides):
    data = {
        "prefijo": bodega.prefijo,
        "anio": 2024,
        "mes": 6,
        "dia": 20,
    }
    data.update(overrides)
    return data


def _crear_documento_editable(admin, bodega, tipo, **overrides):
    defaults = {
        "tipo_comprobante": tipo,
        "prefijo": bodega.prefijo,
        "usuario": admin,
        "anulado": False,
        "estado_edicion": EstadoEdicionDocumentoCtChoices.EN_EDICION,
    }
    defaults.update(overrides)
    return DocumentoCtFactory(**defaults)


def _crear_tercero(*, activo: bool = True) -> Tercero:
    tipo_id = TipoDeIdentificacion.objects.first()
    if tipo_id is None:
        tipo_id = TipoDeIdentificacion.objects.create(
            descripcion="Tipo identificación CT"
        )
    return Tercero.objects.create(
        tipo_identificacion=tipo_id,
        identificacion=f"TCT{uuid4().hex[:12]}",
        descripcion="Tercero prueba documento CT",
        activo=activo,
    )


def _error_code(response):
    return response.data["errors"][0]["code"]


@pytest.mark.django_db
class TestDocumentoCtUpdateOk:
    def test_update_valido_200(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, dia=25, observaciones="Actualizado"),
            format="json",
        )

        assert response.status_code == 200
        assert response.data["message"] == "Documento modificado exitosamente"
        documento.refresh_from_db()
        assert documento.dia == 25
        assert documento.observaciones == "Actualizado"

    def test_mes_13_permitido(self, api_client, admin):
        bodega, tipo = _entorno_base(anio=2024, mes=13)
        documento = _crear_documento_editable(
            admin, bodega, tipo, anio=2024, mes=13, dia=30
        )
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, anio=2024, mes=13, dia=31),
            format="json",
        )

        assert response.status_code == 200
        assert response.data["data"]["mes"] == 13


@pytest.mark.django_db
class TestDocumentoCtUpdateRequeridos:
    @pytest.mark.parametrize("campo", ["prefijo", "anio", "mes", "dia"])
    def test_campo_requerido_faltante(self, api_client, admin, campo):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)
        payload = _payload_update(bodega)
        payload.pop(campo)

        response = api_client.put(f"{URL}{documento.id}/", payload, format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"


@pytest.mark.django_db
class TestDocumentoCtUpdateRangos:
    @pytest.mark.parametrize("anio", [1999, 3000])
    def test_anio_fuera_rango(self, api_client, admin, anio):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, anio=anio),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    @pytest.mark.parametrize("mes", [0, 14])
    def test_mes_fuera_rango(self, api_client, admin, mes):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, mes=mes),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    @pytest.mark.parametrize("dia", [0, 32])
    def test_dia_fuera_rango(self, api_client, admin, dia):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, dia=dia),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_prefijo_supera_5_caracteres_servicio(self, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        with pytest.raises(Exception) as exc:
            DocumentoCtService.modificar(
                admin,
                documento.id,
                {
                    "prefijo": "ABCDEF",
                    "anio": 2024,
                    "mes": 6,
                    "dia": 1,
                },
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_006"


@pytest.mark.django_db
class TestDocumentoCtUpdateDocumentoEstado:
    def test_sin_permiso_api(self, api_client):
        bodega, tipo = _entorno_base()
        user = UserFactory()
        documento = _crear_documento_editable(user, bodega, tipo)
        api_client.force_authenticate(user=user)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega),
            format="json",
        )

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"

    def test_sin_permiso_servicio(self, admin):
        bodega, tipo = _entorno_base()
        user = UserFactory()
        documento = _crear_documento_editable(admin, bodega, tipo)
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtService.modificar(user, documento.id, _payload_update(bodega))
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"

    def test_documento_no_existe(self, api_client, admin):
        bodega, _ = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}999999/",
            _payload_update(bodega),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "DOCCT_003"

    def test_documento_anulado(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo, anulado=True)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_010"

    def test_documento_cerrado(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(
            admin,
            bodega,
            tipo,
            estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_008"

    def test_documento_editable_permite_modificacion(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega),
            format="json",
        )

        assert response.status_code == 200


@pytest.mark.django_db
class TestDocumentoCtUpdatePeriodo:
    def test_periodo_no_existe(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B02")
        documento = _crear_documento_editable(admin, bodega, tipo, anio=2025, mes=8)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, anio=2025, mes=8),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "PER_003"

    def test_periodo_cerrado(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B03")
        PeriodoFactory(anio=2024, mes=7, estado=EstadoPeriodoChoices.CERRADO)
        documento = _crear_documento_editable(admin, bodega, tipo, anio=2024, mes=7)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, anio=2024, mes=7),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "PER_007"

    def test_periodo_abierto(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega),
            format="json",
        )

        assert response.status_code == 200


@pytest.mark.django_db
class TestDocumentoCtUpdateTercero:
    def test_tercero_no_existe(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, tercero=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "TER_003"

    def test_tercero_inactivo(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        tercero = _crear_tercero(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, tercero=tercero.id),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "TER_007"

    def test_tercero_activo_actualizado(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo, tercero=None)
        tercero = _crear_tercero(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, tercero=tercero.id),
            format="json",
        )

        assert response.status_code == 200
        documento.refresh_from_db()
        assert documento.tercero_id == tercero.id

    def test_sin_tercero_no_altera_campo(self, api_client, admin):
        bodega, tipo = _entorno_base()
        tercero = _crear_tercero(activo=True)
        documento = _crear_documento_editable(admin, bodega, tipo, tercero=tercero)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, observaciones="Sin cambiar tercero"),
            format="json",
        )

        assert response.status_code == 200
        documento.refresh_from_db()
        assert documento.tercero_id == tercero.id


@pytest.mark.django_db
class TestDocumentoCtUpdatePrefijoDuplicado:
    def test_prefijo_sin_bodega(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, prefijo="ZZZ"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_prefijo_valido(self, api_client, admin):
        bodega, tipo = _entorno_base()
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega),
            format="json",
        )

        assert response.status_code == 200

    def test_duplicado_prefijo_numero(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B40")
        _crear_documento_editable(admin, bodega, tipo, numero_documento=100)
        documento2 = _crear_documento_editable(
            admin, bodega, tipo, numero_documento=200
        )
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento2.id}/",
            _payload_update(bodega, numero_documento=100),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_002"

    def test_sin_duplicado_permite_actualizacion(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B41")
        documento = _crear_documento_editable(admin, bodega, tipo, numero_documento=50)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, numero_documento=51),
            format="json",
        )

        assert response.status_code == 200
        documento.refresh_from_db()
        assert documento.numero_documento == 51

    def test_mismo_prefijo_numero_sin_conflicto(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B42")
        documento = _crear_documento_editable(admin, bodega, tipo, numero_documento=77)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(
                bodega,
                numero_documento=77,
                observaciones="Solo observaciones",
            ),
            format="json",
        )

        assert response.status_code == 200


@pytest.mark.django_db
class TestDocumentoCtUpdateAuditoria:
    @pytest.mark.auditlog
    def test_genera_log_auditoria(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B50")
        documento = _crear_documento_editable(admin, bodega, tipo)
        api_client.force_authenticate(user=admin)
        before = LogEntry.objects.get_for_model(DocumentoCt).count()

        response = api_client.put(
            f"{URL}{documento.id}/",
            _payload_update(bodega, dia=18),
            format="json",
        )

        assert response.status_code == 200
        after = LogEntry.objects.get_for_model(DocumentoCt).count()
        assert after == before + 1
