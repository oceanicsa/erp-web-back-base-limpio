"""Pruebas — certificado de ReteICA."""

import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import Tercero, TerceroEmail, TerceroTelefono
from ewoa.common.tests.factories import TerceroFactory, TipoDeIdentificacionFactory
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informe/certificado-reteica/"
MUESTRAS_DIR = (
    Path(settings.ROOT_DIR) / "tmp" / "informes_muestra" / "certificado_reteica"
)


def _guardar_muestras() -> bool:
    return os.environ.get("GUARDAR_INFORMES_MUESTRA", "").strip() in (
        "1",
        "true",
        "yes",
    )


def _escribir_muestra(nombre: str, contenido: bytes) -> Path:
    MUESTRAS_DIR.mkdir(parents=True, exist_ok=True)
    destino = MUESTRAS_DIR / nombre
    destino.write_bytes(contenido)
    return destino


def _response_bytes(response) -> bytes:
    if hasattr(response, "content"):
        return response.content
    return b"".join(response.streaming_content)


def _error_code(response):
    return response.data["errors"][0]["code"]


def _dar_permiso(user) -> None:
    ct = ContentType.objects.get_for_model(DocumentoCt)
    perm, _ = Permission.objects.get_or_create(
        codename="certificado_reteica_generate",
        content_type=ct,
        defaults={"name": "Generar certificado ReteICA"},
    )
    user.user_permissions.add(perm)


def _params(cuenta, *, tercero=None, **extra):
    cuenta_id = cuenta.id if hasattr(cuenta, "id") else cuenta
    data = {
        "fecha_inicial": "2024-01-01",
        "fecha_final": "2024-12-31",
        "fecha_expedicion": "2024-12-31",
        "ciudad": "Bogotá",
        "cuentas_contables_retencion": cuenta_id,
    }
    if tercero is not None:
        data["tercero"] = tercero.id if hasattr(tercero, "id") else tercero
    data.update(extra)
    return data


def _crear_periodo(anio=2024, mes=6):
    Periodo.objects.get_or_create(
        anio=anio, mes=mes, defaults={"estado": 1, "activo": True}
    )


def _auth_con_permiso(api_client):
    user = UserFactory()
    _dar_permiso(user)
    api_client.force_authenticate(user=user)
    return user


def _fijar_razon_social(tercero, razon: str) -> None:
    Tercero.objects.filter(pk=tercero.pk).update(descripcion=razon)
    tercero.descripcion = razon


def _setup_movimiento_reteica(
    *,
    fecha_texto="2024-06-15",
    valor=Decimal("180000"),
    base=Decimal("6000000"),
):
    _crear_periodo()
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="24120501",
        descripcion="ReteICA servicios",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(codigo_dian="31")
    tercero = TerceroFactory(
        identificacion="900777888",
        descripcion="PROVEEDOR RETEICA SAS",
        tipo_identificacion=tipo_nit,
        direccion="Carrera 15 # 80-20",
    )
    TerceroEmail.objects.create(tercero=tercero, email="reteica@ejemplo.com")
    TerceroTelefono.objects.create(tercero=tercero, telefono="6015551234")
    _fijar_razon_social(tercero, "PROVEEDOR RETEICA SAS")
    doc = DocumentoCtFactory(
        anio=2024,
        mes=6,
        dia=15,
        fecha_texto=fecha_texto,
        anulado=False,
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=valor,
        debito_credito="C",
        tarifa_origen=Decimal("3"),
        base_tarifa_origen=base,
    )
    return cuenta, tercero


@pytest.mark.django_db
def test_certificado_reteica_sin_permiso_cerreteica_001(api_client):
    user = UserFactory()
    cuenta, tercero = _setup_movimiento_reteica()
    api_client.force_authenticate(user=user)

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 403
    assert _error_code(response) == "CERRETEICA_001"


@pytest.mark.django_db
def test_certificado_reteica_anio_sin_periodo_per_003(api_client):
    _auth_con_permiso(api_client)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)

    response = api_client.get(
        URL,
        {
            "fecha_inicial": "2099-01-01",
            "fecha_final": "2099-12-31",
            "fecha_expedicion": "2099-12-31",
            "ciudad": "Bogotá",
            "cuentas_contables_retencion": cuenta.id,
        },
    )

    assert response.status_code == 404
    assert _error_code(response) == "PER_003"


@pytest.mark.django_db
def test_certificado_reteica_fechas_distinto_anio_cerreteica_006(api_client):
    _auth_con_permiso(api_client)
    cuenta, _ = _setup_movimiento_reteica()

    response = api_client.get(
        URL,
        _params(
            cuenta,
            fecha_inicial="2024-01-01",
            fecha_final="2025-01-31",
        ),
    )

    assert response.status_code == 400
    assert _error_code(response) == "CERRETEICA_006"


@pytest.mark.django_db
def test_certificado_reteica_cuenta_no_existe_puc_003(api_client):
    _auth_con_permiso(api_client)
    _crear_periodo()

    response = api_client.get(URL, _params(999999))

    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_certificado_reteica_tercero_no_existe_ter_003(api_client):
    _auth_con_permiso(api_client)
    cuenta, _ = _setup_movimiento_reteica()

    response = api_client.get(URL, _params(cuenta, tercero=999999))

    assert response.status_code == 404
    assert _error_code(response) == "TER_003"


@pytest.mark.django_db
def test_certificado_reteica_genera_json_con_datos_tercero(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_reteica()

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    cert = response.data["data"]["certificados"][0]
    assert cert["tercero"]["nit"] == "900777888"
    assert cert["tercero"]["razon_social"] == "PROVEEDOR RETEICA SAS"
    assert cert["tercero"]["direccion"] == "Carrera 15 # 80-20"
    assert cert["tercero"]["telefono"] == "6015551234"
    assert cert["total_valor"] == 180000.0


@pytest.mark.django_db
def test_certificado_reteica_filtra_por_rango_fechas(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_reteica(fecha_texto="2024-03-10")
    doc = DocumentoCtFactory(
        anio=2024, mes=8, dia=20, fecha_texto="2024-08-20", anulado=False
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("50000"),
        debito_credito="C",
        tarifa_origen=Decimal("3"),
        base_tarifa_origen=Decimal("1666667"),
    )

    response = api_client.get(
        URL,
        _params(
            cuenta,
            tercero=tercero,
            fecha_inicial="2024-01-01",
            fecha_final="2024-06-30",
        ),
    )

    assert response.status_code == 200
    assert response.data["data"]["certificados"][0]["total_valor"] == 180000.0


@pytest.mark.django_db
def test_certificado_reteica_debito_resta_valor(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_reteica(valor=Decimal("100000"))
    doc = DocumentoCtFactory(
        anio=2024, mes=7, dia=10, fecha_texto="2024-07-10", anulado=False
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("40000"),
        debito_credito="D",
        tarifa_origen=Decimal("3"),
        base_tarifa_origen=Decimal("1333333"),
    )

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    assert response.data["data"]["certificados"][0]["total_valor"] == 60000.0


@pytest.mark.django_db
def test_certificado_reteica_negativo_no_genera(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_reteica(valor=Decimal("10000"))
    doc = DocumentoCtFactory(
        anio=2024, mes=8, dia=5, fecha_texto="2024-08-05", anulado=False
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("50000"),
        debito_credito="D",
        tarifa_origen=Decimal("3"),
        base_tarifa_origen=Decimal("1666667"),
    )

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    assert response.data["data"]["total_certificados"] == 0


@pytest.mark.django_db
def test_certificado_reteica_expande_cuenta_mayor(api_client):
    _auth_con_permiso(api_client)
    _crear_periodo()
    mayor = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_contable="2412",
        descripcion="ReteICA",
    )
    detalle = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="24120502",
        descripcion="ReteICA honorarios",
        cuenta_padre=mayor,
        requiere_nit=True,
    )
    tercero = TerceroFactory(identificacion="800222333")
    doc = DocumentoCtFactory(
        anio=2024, mes=6, dia=12, fecha_texto="2024-06-12", anulado=False
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=detalle,
        tercero=tercero,
        valor_movimiento=Decimal("90000"),
        debito_credito="C",
        tarifa_origen=Decimal("9.66"),
        base_tarifa_origen=Decimal("931677"),
    )

    response = api_client.get(URL, _params(mayor, tercero=tercero))

    assert response.status_code == 200
    assert response.data["data"]["certificados"][0]["cuenta_contable"] == "2412"


@pytest.mark.django_db
@patch("ewoa.common.services.correo_transaccional.enviar_correo_transaccional")
def test_certificado_reteica_email_sin_tercero_rechazado(mock_enviar, api_client):
    _auth_con_permiso(api_client)
    cuenta, _ = _setup_movimiento_reteica()

    response = api_client.get(
        URL,
        _params(cuenta, enviar_por_email="true"),
    )

    assert response.status_code == 400
    assert _error_code(response) == "CERRETEICA_006"
    mock_enviar.assert_not_called()


@pytest.mark.django_db
@patch("ewoa.common.services.correo_transaccional.enviar_correo_transaccional")
def test_certificado_reteica_envia_email(mock_enviar, api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_reteica()

    response = api_client.get(
        URL,
        _params(cuenta, tercero=tercero, enviar_por_email="true"),
    )

    assert response.status_code == 200
    assert response.data["data"]["correos_enviados"] == 1
    mock_enviar.assert_called_once()


@pytest.mark.django_db
def test_certificado_reteica_pdf(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_reteica()

    response = api_client.get(
        URL, {**_params(cuenta, tercero=tercero), "imprimir": "true"}
    )

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert _response_bytes(response)[:4] == b"%PDF"


def _setup_escenario_visual():
    _crear_periodo()
    mayor = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_contable="2412",
        descripcion="ReteICA",
    )
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="24120510",
        descripcion="ReteICA por servicios",
        cuenta_padre=mayor,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(codigo_dian="31")
    tercero = TerceroFactory(
        identificacion="900321654",
        descripcion="SERVICIOS MUNICIPIO SAS",
        tipo_identificacion=tipo_nit,
        direccion="Av. Chile # 19-45",
    )
    TerceroTelefono.objects.create(tercero=tercero, telefono="6017654321")
    _fijar_razon_social(tercero, "SERVICIOS MUNICIPIO SAS")
    doc = DocumentoCtFactory(
        anio=2024, mes=4, dia=18, fecha_texto="2024-04-18", anulado=False
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("120000"),
        debito_credito="C",
        tarifa_origen=Decimal("9.66"),
        base_tarifa_origen=Decimal("1242236"),
    )
    return mayor, tercero


@pytest.mark.django_db
@pytest.mark.informe_muestra
class TestCertificadoReteicaExportMuestras:
    @pytest.fixture(autouse=True)
    def _requiere_guardar_muestras(self):
        if not _guardar_muestras():
            pytest.skip(
                "Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF de muestra."
            )

    def test_genera_pdf_muestra_visual(self, api_client):
        _auth_con_permiso(api_client)
        mayor, tercero = _setup_escenario_visual()

        response = api_client.get(
            URL,
            {
                **_params(
                    mayor,
                    tercero=tercero,
                    fecha_inicial="2024-01-01",
                    fecha_final="2024-12-31",
                    observacion="Certificado ReteICA — muestra visual",
                ),
                "imprimir": "true",
            },
        )

        assert response.status_code == 200
        destino = _escribir_muestra(
            "certificado_reteica_muestra.pdf",
            _response_bytes(response),
        )
        assert destino.is_file()
        assert destino.stat().st_size > 1000
