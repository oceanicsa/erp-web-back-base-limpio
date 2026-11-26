"""Pruebas unitarias — PUT ítems documentos contables (items-documentos-ct)."""

from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
)
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.documento_ct_item_service import DocumentoCtItemService
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)
from ewoa.core.tests.factories import CentroDeCostoFactory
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
            descripcion="Tipo identificación item CT upd"
        )
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TIU{uuid4().hex[:12]}",
        descripcion="Tercero prueba update item CT",
        activo=activo,
    )


def _cuenta_movimiento(**kwargs):
    defaults = {
        "cuenta_contable": f"110506{uuid4().hex[:4]}",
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
        "prefijo": f"U{uuid4().hex[:2].upper()}",
        "numero_documento": DocumentoCt.objects.count() + 1,
        "usuario": admin,
        "anio": anio,
        "mes": mes,
        "anulado": False,
        "estado_edicion": EstadoEdicionDocumentoCtChoices.EN_EDICION,
    }
    defaults.update(kwargs)
    return DocumentoCtFactory(**defaults)


def _payload_update(cuenta, **overrides):
    data = {
        "cuenta_contable": cuenta.id,
        "valor_movimiento": "250.75",
        "debito_credito": "C",
    }
    data.update(overrides)
    return data


def _crear_item(admin, documento=None, cuenta=None):
    documento = documento or _documento_editable(admin)
    cuenta = cuenta or _cuenta_movimiento()
    return DocumentoCtItemFactory(
        documento=documento,
        cuenta_contable=cuenta,
        numero_item=1,
        valor_movimiento=Decimal("100"),
        debito_credito="D",
    )


@pytest.mark.django_db
class TestDocumentoCtItemUpdateOk:
    def test_modificacion_exitosa_200(self, api_client, admin):
        item = _crear_item(admin)
        nueva_cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(nueva_cuenta, observaciones="Actualizado"),
            format="json",
        )

        assert response.status_code == 200
        assert response.data["message"] == "Item modificado exitosamente"
        data = response.data["data"]
        assert data["id"] == item.id
        assert data["numero_item"] == 1
        assert data["cuenta_contable"] == nueva_cuenta.id
        assert Decimal(str(data["valor_movimiento"])) == Decimal("250.75")
        assert data["debito_credito"] == "C"
        assert data["observaciones"] == "Actualizado"

    def test_periodo_abierto_permite_modificacion(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 200

    def test_sin_tercero_cuando_cuenta_no_lo_requiere(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento(requiere_nit=False)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 200
        assert response.data["data"]["tercero"] is None

    def test_sin_centro_cuando_cuenta_no_lo_requiere(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento(requiere_centro_costo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 200
        assert response.data["data"]["centro_costo"] is None


@pytest.mark.django_db
class TestDocumentoCtItemUpdatePermisoDocumento:
    def test_sin_permiso_modificar(self, api_client):
        item = _crear_item(UserFactory())
        cuenta = _cuenta_movimiento()
        user = UserFactory()
        api_client.force_authenticate(user=user)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 403
        assert _error_code(response) == "DOCCT_001"

    def test_sin_permiso_servicio(self, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        user = UserFactory()
        with pytest.raises(DocumentoCtPermissionError) as exc:
            DocumentoCtItemService.modificar(
                user,
                item.id,
                _payload_update(cuenta),
            )
        assert exc.value.detail["errors"][0]["code"] == "DOCCT_001"

    @patch(
        "ewoa.contabilidad.services.documento_ct_service.DocumentoCtService.obtener_editable"
    )
    def test_documento_no_existe(self, mock_editable, api_client, admin):
        mock_editable.side_effect = DocumentoCtNoEncontradoError()
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 404
        assert _error_code(response) == "DOCCT_003"

    def test_documento_cerrado(self, api_client, admin):
        documento = _documento_editable(
            admin, estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO
        )
        item = _crear_item(admin, documento=documento)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_008"

    def test_documento_anulado(self, api_client, admin):
        documento = _documento_editable(admin, anulado=True)
        item = _crear_item(admin, documento=documento)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_010"


@pytest.mark.django_db
class TestDocumentoCtItemUpdatePeriodo:
    def test_periodo_cerrado(self, api_client, admin):
        PeriodoFactory(anio=2024, mes=9, estado=EstadoPeriodoChoices.CERRADO)
        documento = _documento_editable(admin, mes=9, crear_periodo=False)
        item = _crear_item(admin, documento=documento)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "PER_007"


@pytest.mark.django_db
class TestDocumentoCtItemUpdateRequeridos:
    @pytest.mark.parametrize(
        "campo",
        ["cuenta_contable", "valor_movimiento", "debito_credito"],
    )
    def test_campo_requerido_faltante(self, api_client, admin, campo):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)
        data = _payload_update(cuenta)
        del data[campo]

        response = api_client.put(f"{URL}{item.id}/", data, format="json")

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == campo

    def test_tercero_requerido_falta(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento(requiere_nit=True)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == "tercero"

    def test_centro_requerido_falta(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento(requiere_centro_costo=True)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_004"
        assert _error_field(response) == "centro_costo"


@pytest.mark.django_db
class TestDocumentoCtItemUpdateCuenta:
    def test_cuenta_no_existe(self, api_client, admin):
        item = _crear_item(admin)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(_cuenta_movimiento(), cuenta_contable=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "PUC_003"

    def test_cuenta_inactiva(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "PUC_007"

    def test_cuenta_no_movimiento_puc_020(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento(tipo_cuenta=TipoCuentaChoices.MAYOR)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 400
        assert _error_code(response) == "PUC_020"


@pytest.mark.django_db
class TestDocumentoCtItemUpdateTerceroCentro:
    def test_tercero_no_existe(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, tercero=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "TER_003"

    def test_tercero_inactivo(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        tercero = _crear_tercero(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, tercero=tercero.id),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "TER_007"

    def test_centro_no_existe(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, centro_costo=999999),
            format="json",
        )

        assert response.status_code == 404
        assert _error_code(response) == "CENCOS_003"

    def test_centro_inactivo(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        centro = CentroDeCostoFactory(activo=False)
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, centro_costo=centro.id),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "CENCOS_007"


@pytest.mark.django_db
class TestDocumentoCtItemUpdateFormato:
    def test_valor_movimiento_cero(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, valor_movimiento="0"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_valor_movimiento_negativo(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, valor_movimiento="-5"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_debito_credito_invalido(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, debito_credito="X"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    def test_valor_movimiento_no_numerico(self, api_client, admin):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, valor_movimiento="no-num"),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"

    @pytest.mark.parametrize(
        "campo",
        [
            "tarifa_origen",
            "valor_tarifa_origen",
            "base_tarifa_origen",
            "tarifa_iva_origen",
        ],
    )
    def test_retencion_formato_invalido(self, api_client, admin, campo):
        item = _crear_item(admin)
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}{item.id}/",
            _payload_update(cuenta, **{campo: "invalido"}),
            format="json",
        )

        assert response.status_code == 400
        assert _error_code(response) == "DOCCT_006"
        assert _error_field(response) == campo


@pytest.mark.django_db
class TestDocumentoCtItemUpdateItem:
    def test_item_no_existe(self, api_client, admin):
        cuenta = _cuenta_movimiento()
        api_client.force_authenticate(user=admin)

        response = api_client.put(
            f"{URL}999999/", _payload_update(cuenta), format="json"
        )

        assert response.status_code == 404
        assert _error_code(response) == "ITEMDCT_003"
