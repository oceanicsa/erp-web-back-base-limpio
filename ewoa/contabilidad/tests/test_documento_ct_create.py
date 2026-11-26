"""Pruebas unitarias — POST documentos contables (documentos-ct)."""

from decimal import Decimal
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
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import (
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.core.tests.factories import TerceroFactory
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/documentos-ct/"


def _entorno_base(*, anio=2024, mes=6, prefijo="B01"):
    """Período abierto, bodega con prefijo y tipo de comprobante activo."""
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(prefijo=prefijo)
    tipo = TipoComprobanteFactory(activo=True)
    return bodega, tipo


def _payload(bodega, tipo, **overrides):
    data = {
        "tipo_comprobante": tipo.id,
        "prefijo": bodega.prefijo,
        "anio": 2024,
        "mes": 6,
        "dia": 15,
    }
    data.update(overrides)
    return data


def _error_code(response):
    return response.data["errors"][0]["code"]


def _crear_tercero(*, activo: bool = True) -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(descripcion="Tipo identificación CT")
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TCT{uuid4().hex[:12]}",
        descripcion="Tercero prueba documento CT",
        activo=activo,
    )


@pytest.mark.django_db
class TestDocumentoCtCreateOk:
    def test_create_datos_validos_201(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)
        before = DocumentoCt.objects.count()

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201
        assert response.data["message"] == "Documento creado exitosamente"
        assert DocumentoCt.objects.count() == before + 1

    def test_respuesta_incluye_campos_principales(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201
        data = response.data["data"]
        for campo in (
            "id",
            "tipo_comprobante",
            "prefijo",
            "numero_documento",
            "anio",
            "mes",
            "dia",
            "fecha_texto",
            "estado_edicion",
            "anulado",
            "created_at",
            "updated_at",
        ):
            assert campo in data

    def test_mes_13_cierre_permitido(self, api_client, admin):
        bodega, tipo = _entorno_base(anio=2024, mes=13)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(bodega, tipo, anio=2024, mes=13, dia=31),
            format="json",
        )

        assert response.status_code == 201
        assert response.data["data"]["mes"] == 13

    def test_periodo_abierto_permite_creacion(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201


@pytest.mark.django_db
class TestDocumentoCtCreateRequeridos:
    @pytest.mark.parametrize(
        "campo",
        ["tipo_comprobante", "prefijo", "anio", "mes", "dia"],
    )
    def test_campo_requerido_faltante(self, api_client, admin, campo):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)
        payload = _payload(bodega, tipo)
        payload.pop(campo)
        before = DocumentoCt.objects.count()

        response = api_client.post(URL, payload, format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert response.data["errors"][0]["field"] == campo
        assert DocumentoCt.objects.count() == before


@pytest.mark.django_db
class TestDocumentoCtCreateRangos:
    @pytest.mark.parametrize("anio", [1999, 3000])
    def test_anio_fuera_rango(self, api_client, admin, anio):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL, _payload(bodega, tipo, anio=anio), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    @pytest.mark.parametrize("mes", [0, 14])
    def test_mes_fuera_rango(self, api_client, admin, mes):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo, mes=mes), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    @pytest.mark.parametrize("dia", [0, 32])
    def test_dia_fuera_rango(self, api_client, admin, dia):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo, dia=dia), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_prefijo_supera_5_caracteres_servicio(self, admin):
        bodega, tipo = _entorno_base(prefijo="B01")
        with pytest.raises(Exception) as exc:
            DocumentoCtService.adicionar(
                admin,
                {
                    "tipo_comprobante": tipo.id,
                    "prefijo": "ABCDEF",
                    "anio": 2024,
                    "mes": 6,
                    "dia": 1,
                },
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_006"


@pytest.mark.django_db
class TestDocumentoCtCreatePermiso:
    def test_sin_permiso_servicio(self):
        bodega, tipo = _entorno_base()
        user = UserFactory()
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtService.adicionar(user, _payload(bodega, tipo))
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"

    def test_sin_permiso_api(self, api_client):
        bodega, tipo = _entorno_base()
        user = UserFactory()
        api_client.force_authenticate(user=user)
        before = DocumentoCt.objects.count()

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"
        assert DocumentoCt.objects.count() == before


@pytest.mark.django_db
class TestDocumentoCtCreateFecha:
    def test_fecha_calendario_invalida(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(bodega, tipo, anio=2024, mes=2, dia=31),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"


@pytest.mark.django_db
class TestDocumentoCtCreatePeriodo:
    def test_periodo_no_existe(self, api_client, admin):
        bodega = BodegaFactory(prefijo="B02")
        tipo = TipoComprobanteFactory(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 404
        assert _error_code(response) == "PER_003"

    def test_periodo_cerrado(self, api_client, admin):
        bodega = BodegaFactory(prefijo="B03")
        tipo = TipoComprobanteFactory(activo=True)
        PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.CERRADO)
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "PER_007"


@pytest.mark.django_db
class TestDocumentoCtCreateTipoComprobante:
    def test_tipo_no_existe(self, api_client, admin):
        bodega, _tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(bodega, _tipo, tipo_comprobante=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "TIPCOMP_003"

    def test_tipo_inactivo(self, api_client, admin):
        bodega, _ = _entorno_base()
        tipo_inactivo = TipoComprobanteFactory(activo=False)
        PeriodoFactory(anio=2024, mes=7, estado=EstadoPeriodoChoices.ABIERTO)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            {
                "tipo_comprobante": tipo_inactivo.id,
                "prefijo": bodega.prefijo,
                "anio": 2024,
                "mes": 7,
                "dia": 1,
            },
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "TIPCOMP_007"

    def test_tipo_activo_permite_creacion(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201


@pytest.mark.django_db
class TestDocumentoCtCreateTercero:
    def test_tercero_no_existe(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(bodega, tipo, tercero=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "TER_003"

    def test_tercero_inactivo(self, api_client, admin):
        bodega, tipo = _entorno_base()
        tercero = _crear_tercero(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(bodega, tipo, tercero=tercero.id),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "TER_007"

    def test_tercero_activo_registrado(self, api_client, admin):
        bodega, tipo = _entorno_base()
        tercero = _crear_tercero(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(bodega, tipo, tercero=tercero.id),
            format="json",
        )

        assert response.status_code == 201
        assert response.data["data"]["tercero"] == tercero.id

    def test_sin_tercero_permitido(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201
        assert response.data["data"]["tercero"] is None


@pytest.mark.django_db
class TestDocumentoCtCreatePrefijo:
    def test_prefijo_sin_bodega(self, api_client, admin):
        _, tipo = _entorno_base()
        PeriodoFactory(anio=2024, mes=8, estado=EstadoPeriodoChoices.ABIERTO)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            {
                "tipo_comprobante": tipo.id,
                "prefijo": "ZZZ",
                "anio": 2024,
                "mes": 8,
                "dia": 1,
            },
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_prefijo_bodega_valida(self, api_client, admin):
        bodega, tipo = _entorno_base()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201
        assert response.data["data"]["prefijo"] == bodega.prefijo


@pytest.mark.django_db
class TestDocumentoCtCreateConsecutivo:
    def test_sin_consecutivo_previo_asigna_uno(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B10")
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201
        assert response.data["data"]["numero_documento"] == 1
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 2

    def test_con_consecutivo_previo_asigna_siguiente(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B11")
        TipoComprobanteConsecutivoFactory(
            tipo_comprobante=tipo,
            bodega=bodega,
            consecutivo=5,
        )
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201
        assert response.data["data"]["numero_documento"] == 5
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 6

    def test_incrementa_consecutivo_tras_crear(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B12")
        api_client.force_authenticate(user=admin)

        api_client.post(URL, _payload(bodega, tipo), format="json")
        response2 = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response2.status_code == 201
        assert response2.data["data"]["numero_documento"] == 2
        reg = TipoComprobanteConsecutivo.objects.get(
            tipo_comprobante=tipo, bodega=bodega
        )
        assert reg.consecutivo == 3


@pytest.mark.django_db
class TestDocumentoCtCreateDefaults:
    def test_valores_por_defecto_y_usuario(self, api_client, admin):
        PeriodoFactory(anio=2024, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        bodega = BodegaFactory(prefijo="B20")
        tipo = TipoComprobanteFactory(activo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(bodega, tipo, anio=2024, mes=3, dia=7),
            format="json",
        )

        assert response.status_code == 201
        doc = DocumentoCt.objects.get(pk=response.data["data"]["id"])
        assert doc.anulado is False
        assert doc.estado_edicion == EstadoEdicionDocumentoCtChoices.EN_EDICION
        assert doc.total_debitos == Decimal("0")
        assert doc.total_creditos == Decimal("0")
        assert doc.fecha_texto == "2024-03-07"
        assert doc.usuario_id == admin.id

    @pytest.mark.auditlog
    def test_genera_log_auditoria(self, api_client, admin):
        bodega, tipo = _entorno_base(prefijo="B21")
        api_client.force_authenticate(user=admin)
        before = LogEntry.objects.get_for_model(DocumentoCt).count()

        response = api_client.post(URL, _payload(bodega, tipo), format="json")

        assert response.status_code == 201
        after = LogEntry.objects.get_for_model(DocumentoCt).count()
        assert after == before + 1
