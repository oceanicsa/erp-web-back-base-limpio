"""Pruebas unitarias — POST ítems documentos contables (items-documentos-ct)."""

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
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)
from ewoa.core.tests.factories import CentroDeCostoFactory as CoreCentroFactory
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/items-documentos-ct/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _error_field(response):
    return response.data["errors"][0]["field"]


def _crear_tercero(*, activo: bool = True) -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(
            descripcion="Tipo identificación item CT"
        )
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TIT{uuid4().hex[:12]}",
        descripcion="Tercero prueba item CT",
        activo=activo,
    )


def _cuenta_movimiento(**kwargs):
    defaults = {
        "cuenta_contable": f"110505{uuid4().hex[:4]}",
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "activo": True,
        "requiere_nit": False,
        "requiere_centro_costo": False,
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def _documento_editable(admin, *, anio=2024, mes=6, crear_periodo=True, **kwargs):
    if crear_periodo:
        PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoComprobanteFactory(activo=True)
    defaults = {
        "tipo_comprobante": tipo,
        "prefijo": f"I{uuid4().hex[:2].upper()}",
        "numero_documento": DocumentoCt.objects.count() + 1,
        "usuario": admin,
        "anio": anio,
        "mes": mes,
        "anulado": False,
        "estado_edicion": EstadoEdicionDocumentoCtChoices.EN_EDICION,
    }
    defaults.update(kwargs)
    return DocumentoCtFactory(**defaults)


def _payload(documento, cuenta, **overrides):
    data = {
        "documento": documento.id,
        "cuenta_contable": cuenta.id,
        "valor_movimiento": "150.25",
        "debito_credito": "D",
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
class TestDocumentoCtItemCreateOk:
    def test_create_item_exitoso_201(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)
        before = DocumentoCtItem.objects.count()

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 201
        assert response.data["message"] == "Item creado exitosamente"
        assert DocumentoCtItem.objects.count() == before + 1
        data = response.data["data"]
        assert data["documento"] == documento.id
        assert data["numero_item"] == 1
        assert data["cuenta_contable"] == cuenta.id
        assert Decimal(str(data["valor_movimiento"])) == Decimal("150.25")
        assert data["debito_credito"] == "D"

    def test_numero_item_consecutivo(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        r1 = api_client.post(URL, _payload(documento, cuenta), format="json")
        r2 = api_client.post(
            URL,
            _payload(documento, cuenta, debito_credito="C"),
            format="json",
        )

        assert r1.status_code == 201
        assert r2.status_code == 201
        assert r1.data["data"]["numero_item"] == 1
        assert r2.data["data"]["numero_item"] == 2

    def test_con_tercero_y_centro_costo(self, api_client, admin):
        documento = _documento_editable(admin)
        tercero = _crear_tercero()
        centro = CoreCentroFactory(activo=True)
        cuenta = _cuenta_movimiento(requiere_nit=True, requiere_centro_costo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(
                documento,
                cuenta,
                tercero=tercero.id,
                centro_costo=centro.id,
            ),
            format="json",
        )

        assert response.status_code == 201
        data = response.data["data"]
        assert data["tercero"] == tercero.id
        assert data["tercero_identificacion"] == tercero.identificacion
        assert data["centro_costo"] == centro.id
        assert data["centro_costo_desc"] == centro.descripcion

    @pytest.mark.auditlog
    def test_registra_log_auditoria(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)
        before = LogEntry.objects.count()

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 201
        assert LogEntry.objects.count() == before + 1


@pytest.mark.django_db
class TestDocumentoCtItemCreateDocumento:
    def test_documento_no_existe(self, api_client, admin):
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            {
                "documento": 999999,
                "cuenta_contable": cuenta.id,
                "valor_movimiento": "100",
                "debito_credito": "D",
            },
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "DOCCT_003"

    def test_documento_cerrado(self, api_client, admin):
        documento = _documento_editable(
            admin, estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO
        )
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_008"

    def test_documento_anulado(self, api_client, admin):
        documento = _documento_editable(admin, anulado=True)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_010"


@pytest.mark.django_db
class TestDocumentoCtItemCreatePeriodo:
    def test_periodo_no_existe(self, api_client, admin):
        tipo = TipoComprobanteFactory(activo=True)
        documento = DocumentoCtFactory(
            tipo_comprobante=tipo,
            usuario=admin,
            anio=2025,
            mes=8,
            prefijo="P99",
            numero_documento=1,
        )
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 404
        assert _error_code(response) == "PER_003"

    def test_periodo_cerrado(self, api_client, admin):
        PeriodoFactory(anio=2024, mes=7, estado=EstadoPeriodoChoices.CERRADO)
        documento = _documento_editable(admin, mes=7, crear_periodo=False)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "PER_007"


@pytest.mark.django_db
class TestDocumentoCtItemCreateTercero:
    def test_tercero_requerido_no_existe(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(requiere_nit=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, tercero=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "TER_003"

    def test_tercero_requerido_inactivo(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(requiere_nit=True)
        tercero = _crear_tercero(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, tercero=tercero.id),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "TER_007"

    def test_tercero_requerido_falta_campo(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(requiere_nit=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == "tercero"


@pytest.mark.django_db
class TestDocumentoCtItemCreateCentroCosto:
    def test_centro_no_existe(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(requiere_centro_costo=True)
        tercero = _crear_tercero()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(
                documento,
                cuenta,
                tercero=tercero.id,
                centro_costo=999999,
            ),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "CENCOS_003"

    def test_centro_inactivo(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(requiere_centro_costo=True)
        tercero = _crear_tercero()
        centro = CoreCentroFactory(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(
                documento,
                cuenta,
                tercero=tercero.id,
                centro_costo=centro.id,
            ),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "CENCOS_007"

    def test_centro_requerido_falta_campo(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(requiere_centro_costo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == "centro_costo"


@pytest.mark.django_db
class TestDocumentoCtItemCreateRequeridos:
    @pytest.mark.parametrize(
        "campo",
        ["documento", "cuenta_contable", "valor_movimiento", "debito_credito"],
    )
    def test_campo_requerido_faltante(self, api_client, admin, campo):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)
        data = _payload(documento, cuenta)
        del data[campo]

        response = api_client.post(URL, data, format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == campo


@pytest.mark.django_db
class TestDocumentoCtItemCreateFormato:
    def test_debito_credito_invalido(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, debito_credito="X"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_valor_movimiento_no_numerico(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, valor_movimiento="abc"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_valor_movimiento_cero(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, valor_movimiento="0"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_valor_movimiento_negativo(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, valor_movimiento="-10"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_valor_movimiento_excede_limite_decimal(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, valor_movimiento="9" * 20),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == "valor_movimiento"
        mensaje = response.data["errors"][0]["message"].lower()
        assert "valor_movimiento" not in mensaje
        assert "valor del movimiento" in mensaje
        assert "límite numérico" in mensaje


@pytest.mark.django_db
class TestDocumentoCtItemCreateCuenta:
    def test_cuenta_tipo_mayor_puc_020(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(tipo_cuenta=TipoCuentaChoices.MAYOR)
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "PUC_020"

    def test_cuenta_no_existe(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.post(
            URL,
            _payload(documento, cuenta, cuenta_contable=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "PUC_003"

    def test_cuenta_inactiva(self, api_client, admin):
        documento = _documento_editable(admin)
        cuenta = _cuenta_movimiento(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 400
        assert _error_code(response) == "PUC_007"


@pytest.mark.django_db
class TestDocumentoCtItemCreatePermiso:
    def test_sin_permiso_api(self, api_client):
        documento = DocumentoCtFactory()
        cuenta = _cuenta_movimiento()
        user = UserFactory()
        api_client.force_authenticate(user=user)

        response = api_client.post(URL, _payload(documento, cuenta), format="json")

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"

    def test_sin_permiso_servicio(self):
        documento = DocumentoCtFactory()
        cuenta = _cuenta_movimiento()
        user = UserFactory()
        PeriodoFactory(
            anio=documento.anio,
            mes=documento.mes,
            estado=EstadoPeriodoChoices.ABIERTO,
        )
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtItemService.adicionar(
                user,
                {
                    "documento": documento.id,
                    "cuenta_contable": cuenta.id,
                    "valor_movimiento": "10",
                    "debito_credito": "D",
                },
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"
