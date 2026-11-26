"""Pruebas — certificado de retención en la fuente."""

import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType

from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import TerceroEmail
from ewoa.common.tests.factories import TerceroFactory, TipoDeIdentificacionFactory
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informe/certificado-retefuente/"
MUESTRAS_DIR = (
    Path(settings.ROOT_DIR) / "tmp" / "informes_muestra" / "certificado_retefuente"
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
        codename="certificado_retefuente_generate",
        content_type=ct,
        defaults={"name": "Generar certificado retención fuente"},
    )
    user.user_permissions.add(perm)


def _params(cuenta, *, tercero=None, **extra):
    cuenta_id = cuenta.id if hasattr(cuenta, "id") else cuenta
    data = {
        "anio": 2024,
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


def _setup_movimiento_retencion(
    *, anio=2024, valor=Decimal("250000"), base=Decimal("10000000")
):
    _crear_periodo(anio=anio)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="23652501",
        descripcion="Retención fuente servicios",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(codigo_dian="31")
    tercero = TerceroFactory(
        identificacion="900555444",
        descripcion="PROVEEDOR RETEFUENTE SAS",
        tipo_identificacion=tipo_nit,
    )
    TerceroEmail.objects.create(tercero=tercero, email="proveedor@ejemplo.com")
    doc = DocumentoCtFactory(anio=anio, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=valor,
        debito_credito="C",
        tarifa_origen=Decimal("2.5"),
        base_tarifa_origen=base,
    )
    return cuenta, tercero


def _auth_con_permiso(api_client):
    user = UserFactory()
    _dar_permiso(user)
    api_client.force_authenticate(user=user)
    return user


@pytest.mark.django_db
def test_certificado_retefuente_sin_permiso_cerretef_001(api_client):
    user = UserFactory()
    cuenta, tercero = _setup_movimiento_retencion()
    api_client.force_authenticate(user=user)

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 403
    assert _error_code(response) == "CERRETEF_001"


@pytest.mark.django_db
def test_certificado_retefuente_anio_sin_periodo_per_003(api_client):
    user = UserFactory()
    _dar_permiso(user)
    cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
    api_client.force_authenticate(user=user)

    response = api_client.get(
        URL,
        {
            "anio": 2099,
            "fecha_expedicion": "2099-12-31",
            "ciudad": "Bogotá",
            "cuentas_contables_retencion": cuenta.id,
        },
    )

    assert response.status_code == 404
    assert _error_code(response) == "PER_003"


@pytest.mark.django_db
def test_certificado_retefuente_cuenta_no_existe_puc_003(api_client):
    _auth_con_permiso(api_client)
    _crear_periodo()

    response = api_client.get(
        URL,
        {
            "anio": 2024,
            "fecha_expedicion": "2024-12-31",
            "ciudad": "Bogotá",
            "cuentas_contables_retencion": 999999,
        },
    )

    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_certificado_retefuente_cuenta_excluir_no_existe_puc_003(api_client):
    _auth_con_permiso(api_client)
    cuenta, _ = _setup_movimiento_retencion()

    response = api_client.get(
        URL,
        _params(cuenta, cuentas_contables_excluir=999999),
    )

    assert response.status_code == 404
    assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
def test_certificado_retefuente_tercero_no_existe_ter_003(api_client):
    _auth_con_permiso(api_client)
    cuenta, _ = _setup_movimiento_retencion()

    response = api_client.get(URL, _params(cuenta, tercero=999999))

    assert response.status_code == 404
    assert _error_code(response) == "TER_003"


@pytest.mark.parametrize(
    "params",
    [
        {
            "fecha_expedicion": "2024-12-31",
            "ciudad": "Bogotá",
            "cuentas_contables_retencion": 1,
        },
        {
            "anio": 2024,
            "ciudad": "Bogotá",
            "cuentas_contables_retencion": 1,
        },
        {
            "anio": 2024,
            "fecha_expedicion": "2024-12-31",
            "cuentas_contables_retencion": 1,
        },
        {
            "anio": 2024,
            "fecha_expedicion": "2024-12-31",
            "ciudad": "Bogotá",
        },
    ],
)
@pytest.mark.django_db
def test_certificado_retefuente_dato_requerido_cerretef_004(api_client, params):
    _auth_con_permiso(api_client)
    _crear_periodo()

    response = api_client.get(URL, params)

    assert response.status_code == 400
    assert _error_code(response) == "CERRETEF_004"


@pytest.mark.django_db
def test_certificado_retefuente_genera_json(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion()

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    data = response.data["data"]
    assert data["total_certificados"] == 1
    cert = data["certificados"][0]
    assert cert["tercero"]["nit"] == "900555444"
    assert cert["total_valor"] == 250000.0
    assert cert["lineas"][0]["tarifa"] == 2.5
    assert len(cert["mensajes_legales"]) == 3
    assert "Bogotá" in cert["mensajes_legales"][0]


@pytest.mark.django_db
def test_certificado_retefuente_debito_resta_valor(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion(valor=Decimal("100000"))
    doc = DocumentoCtFactory(anio=2024, mes=7, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("40000"),
        debito_credito="D",
        tarifa_origen=Decimal("2.5"),
        base_tarifa_origen=Decimal("1600000"),
    )

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    assert response.data["data"]["certificados"][0]["total_valor"] == 60000.0


@pytest.mark.django_db
def test_certificado_retefuente_negativo_no_genera(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion(valor=Decimal("10000"))
    doc = DocumentoCtFactory(anio=2024, mes=8, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("50000"),
        debito_credito="D",
        tarifa_origen=Decimal("2.5"),
        base_tarifa_origen=Decimal("2000000"),
    )

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    assert response.data["data"]["total_certificados"] == 0


@pytest.mark.django_db
def test_certificado_retefuente_expande_cuenta_mayor(api_client):
    _auth_con_permiso(api_client)
    _crear_periodo()
    mayor = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_contable="2365",
        descripcion="Retenciones en la fuente",
    )
    detalle = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="23652502",
        descripcion="Retención honorarios",
        cuenta_padre=mayor,
        requiere_nit=True,
    )
    tercero = TerceroFactory(identificacion="800111222")
    doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=detalle,
        tercero=tercero,
        valor_movimiento=Decimal("150000"),
        debito_credito="C",
        tarifa_origen=Decimal("10"),
        base_tarifa_origen=Decimal("1500000"),
    )

    response = api_client.get(URL, _params(mayor, tercero=tercero))

    assert response.status_code == 200
    cert = response.data["data"]["certificados"][0]
    assert cert["cuenta_contable"] == "2365"
    assert cert["total_valor"] == 150000.0


@pytest.mark.django_db
def test_certificado_retefuente_excluye_cuentas(api_client):
    _auth_con_permiso(api_client)
    _crear_periodo()
    mayor = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_contable="2365",
        descripcion="Retenciones",
    )
    incluir = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="23652510",
        descripcion="Retención incluida",
        cuenta_padre=mayor,
        requiere_nit=True,
    )
    excluir = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="23652511",
        descripcion="Retención excluida",
        cuenta_padre=mayor,
        requiere_nit=True,
    )
    tercero = TerceroFactory(identificacion="800333444")
    doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=incluir,
        tercero=tercero,
        valor_movimiento=Decimal("100000"),
        debito_credito="C",
        tarifa_origen=Decimal("2.5"),
        base_tarifa_origen=Decimal("4000000"),
    )
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=excluir,
        tercero=tercero,
        valor_movimiento=Decimal("500000"),
        debito_credito="C",
        tarifa_origen=Decimal("2.5"),
        base_tarifa_origen=Decimal("20000000"),
    )

    response = api_client.get(
        URL,
        _params(mayor, tercero=tercero, cuentas_contables_excluir=excluir.id),
    )

    assert response.status_code == 200
    data = response.data["data"]
    assert data["total_certificados"] == 1
    assert data["certificados"][0]["total_valor"] == 100000.0


@pytest.mark.django_db
def test_certificado_retefuente_filtra_por_tercero(api_client):
    _auth_con_permiso(api_client)
    _crear_periodo()
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="23652520",
        descripcion="Retención filtro",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tercero_a = TerceroFactory(identificacion="900111001", descripcion="Tercero A")
    tercero_b = TerceroFactory(identificacion="900111002", descripcion="Tercero B")
    doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    for tercero, valor in ((tercero_a, "80000"), (tercero_b, "120000")):
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=Decimal(valor),
            debito_credito="C",
            tarifa_origen=Decimal("2.5"),
            base_tarifa_origen=Decimal("1000000"),
        )

    response = api_client.get(URL, _params(cuenta, tercero=tercero_a))

    assert response.status_code == 200
    data = response.data["data"]
    assert data["total_certificados"] == 1
    assert data["certificados"][0]["tercero"]["nit"] == "900111001"


@pytest.mark.django_db
def test_certificado_retefuente_multiples_terceros(api_client):
    _auth_con_permiso(api_client)
    _crear_periodo()
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="23652530",
        descripcion="Retención múltiple",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_nit=True,
    )
    tercero_a = TerceroFactory(identificacion="900222001")
    tercero_b = TerceroFactory(identificacion="900222002")
    doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    for tercero in (tercero_a, tercero_b):
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=Decimal("50000"),
            debito_credito="C",
            tarifa_origen=Decimal("2.5"),
            base_tarifa_origen=Decimal("2000000"),
        )

    response = api_client.get(URL, _params(cuenta))

    assert response.status_code == 200
    assert response.data["data"]["total_certificados"] == 2


@pytest.mark.django_db
def test_certificado_retefuente_multiples_tarifas_en_lineas(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion(valor=Decimal("100000"))
    doc = DocumentoCtFactory(anio=2024, mes=9, anulado=False)
    DocumentoCtItemFactory(
        documento=doc,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("50000"),
        debito_credito="C",
        tarifa_origen=Decimal("3.5"),
        base_tarifa_origen=Decimal("1428571"),
    )

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    lineas = response.data["data"]["certificados"][0]["lineas"]
    assert len(lineas) == 2
    tarifas = sorted(linea["tarifa"] for linea in lineas)
    assert tarifas == [2.5, 3.5]
    assert response.data["data"]["certificados"][0]["total_valor"] == 150000.0


@pytest.mark.django_db
def test_certificado_retefuente_observacion(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion()

    response = api_client.get(
        URL,
        _params(cuenta, tercero=tercero, observacion="Certificado anual proveedores"),
    )

    assert response.status_code == 200
    assert response.data["data"]["observacion"] == "Certificado anual proveedores"


@pytest.mark.django_db
def test_certificado_retefuente_excluye_documentos_anulados(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion()
    doc_anulado = DocumentoCtFactory(anio=2024, mes=10, anulado=True)
    DocumentoCtItemFactory(
        documento=doc_anulado,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("999999"),
        debito_credito="C",
        tarifa_origen=Decimal("2.5"),
        base_tarifa_origen=Decimal("10000000"),
    )

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    assert response.data["data"]["certificados"][0]["total_valor"] == 250000.0


@pytest.mark.django_db
def test_certificado_retefuente_otro_anio_sin_certificados(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion(anio=2024)
    _crear_periodo(anio=2023, mes=12)

    response = api_client.get(
        URL,
        {
            "anio": 2023,
            "fecha_expedicion": "2023-12-31",
            "ciudad": "Medellín",
            "cuentas_contables_retencion": cuenta.id,
            "tercero": tercero.id,
        },
    )

    assert response.status_code == 200
    assert response.data["data"]["total_certificados"] == 0


@pytest.mark.django_db
@patch("ewoa.common.services.correo_transaccional.enviar_correo_transaccional")
def test_certificado_retefuente_email_sin_tercero_rechazado(mock_enviar, api_client):
    _auth_con_permiso(api_client)
    cuenta, _ = _setup_movimiento_retencion()

    response = api_client.get(
        URL,
        _params(cuenta, enviar_por_email="true"),
    )

    assert response.status_code == 400
    assert _error_code(response) == "CERRETEF_006"
    mock_enviar.assert_not_called()


@pytest.mark.django_db
def test_certificado_retefuente_excluye_mes_cierre(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion()
    doc_cierre = DocumentoCtFactory(
        anio=2024, mes=13, dia=31, fecha_texto="2024-13-31", anulado=False
    )
    DocumentoCtItemFactory(
        documento=doc_cierre,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("999999"),
        debito_credito="C",
        tarifa_origen=Decimal("2.5"),
        base_tarifa_origen=Decimal("39999960"),
    )

    response = api_client.get(URL, _params(cuenta, tercero=tercero))

    assert response.status_code == 200
    assert response.data["data"]["certificados"][0]["total_valor"] == 250000.0


@pytest.mark.django_db
@patch("ewoa.common.services.correo_transaccional.enviar_correo_transaccional")
def test_certificado_retefuente_envia_email(mock_enviar, api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion()

    response = api_client.get(
        URL,
        _params(cuenta, tercero=tercero, enviar_por_email="true"),
    )

    assert response.status_code == 200
    data = response.data["data"]
    assert data["enviado_por_email"] is True
    assert data["correos_enviados"] == 1
    assert data["advertencias_correo"] == []
    mock_enviar.assert_called_once()
    assert mock_enviar.call_args.kwargs["destinatarios"] == ["proveedor@ejemplo.com"]


@pytest.mark.django_db
@patch("ewoa.common.services.correo_transaccional.enviar_correo_transaccional")
def test_certificado_retefuente_email_sin_correo_advertencia(mock_enviar, api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion()
    TerceroEmail.objects.filter(tercero=tercero).delete()

    response = api_client.get(
        URL,
        _params(cuenta, tercero=tercero, enviar_por_email="true"),
    )

    assert response.status_code == 200
    data = response.data["data"]
    assert data["correos_enviados"] == 0
    assert len(data["advertencias_correo"]) == 1
    assert "sin correo" in data["advertencias_correo"][0].lower()
    mock_enviar.assert_not_called()


@pytest.mark.django_db
def test_certificado_retefuente_pdf(api_client):
    _auth_con_permiso(api_client)
    cuenta, tercero = _setup_movimiento_retencion()

    response = api_client.get(
        URL, {**_params(cuenta, tercero=tercero), "imprimir": "true"}
    )

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    content = _response_bytes(response)
    assert content[:4] == b"%PDF"
    assert "certificado_retefuente_" in response["Content-Disposition"]


def _setup_escenario_visual():
    """Escenario con varios terceros y tarifas para revisión visual del PDF."""
    _crear_periodo()
    mayor = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.MAYOR,
        cuenta_contable="2365",
        descripcion="Retenciones en la fuente",
    )
    cuenta_servicios = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="23652501",
        descripcion="Retención por servicios",
        cuenta_padre=mayor,
        requiere_nit=True,
    )
    cuenta_honorarios = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="23652502",
        descripcion="Retención por honorarios",
        cuenta_padre=mayor,
        requiere_nit=True,
    )
    tipo_nit = TipoDeIdentificacionFactory(codigo_dian="31")
    tercero_a = TerceroFactory(
        identificacion="900123456",
        descripcion="CONSULTORÍA Y SERVICIOS SAS",
        tipo_identificacion=tipo_nit,
    )
    tercero_b = TerceroFactory(
        identificacion="800987654",
        descripcion="PROFESIONAL INDEPENDIENTE LTDA",
        tipo_identificacion=tipo_nit,
    )
    TerceroEmail.objects.create(tercero=tercero_a, email="consultoria@ejemplo.com")
    doc = DocumentoCtFactory(anio=2024, mes=6, anulado=False)
    movimientos = [
        (cuenta_servicios, tercero_a, "250000", "2.5", "10000000"),
        (cuenta_servicios, tercero_a, "75000", "3.5", "2142857"),
        (cuenta_honorarios, tercero_b, "180000", "10", "1800000"),
        (cuenta_honorarios, tercero_b, "20000", "2.5", "800000"),
    ]
    for cuenta, tercero, valor, tarifa, base in movimientos:
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=Decimal(valor),
            debito_credito="C",
            tarifa_origen=Decimal(tarifa),
            base_tarifa_origen=Decimal(base),
        )
    return mayor, tercero_a


@pytest.mark.django_db
@pytest.mark.informe_muestra
class TestCertificadoRetefuenteExportMuestras:
    """
    Genera PDF en disco para revisión visual.

    Ejecutar:
        GUARDAR_INFORMES_MUESTRA=1 docker exec ewoa_testing_local_django \\
            python -m pytest ewoa/contabilidad/tests/test_certificado_retefuente_informe.py::TestCertificadoRetefuenteExportMuestras -q

    Archivos en: erp-web-back/tmp/informes_muestra/certificado_retefuente/
    """

    @pytest.fixture(autouse=True)
    def _requiere_guardar_muestras(self):
        if not _guardar_muestras():
            pytest.skip(
                "Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF de muestra."
            )

    def test_genera_pdf_muestra_visual(self, api_client):
        _auth_con_permiso(api_client)
        mayor, tercero_a = _setup_escenario_visual()

        response = api_client.get(
            URL,
            {
                **_params(
                    mayor,
                    tercero=tercero_a,
                    observacion="Certificado de prueba para revisión visual",
                ),
                "imprimir": "true",
            },
        )

        assert response.status_code == 200
        contenido = _response_bytes(response)
        assert contenido[:4] == b"%PDF"
        destino = _escribir_muestra("certificado_retefuente_muestra.pdf", contenido)
        assert destino.is_file()
        assert destino.stat().st_size > 1000

    def test_genera_pdf_muestra_todos_terceros(self, api_client):
        _auth_con_permiso(api_client)
        mayor, _ = _setup_escenario_visual()

        response = api_client.get(
            URL,
            {
                "anio": 2024,
                "fecha_expedicion": "2024-12-31",
                "ciudad": "Bogotá",
                "cuentas_contables_retencion": mayor.id,
                "observacion": "Todos los beneficiarios — muestra visual",
                "imprimir": "true",
            },
        )

        assert response.status_code == 200
        contenido = _response_bytes(response)
        destino = _escribir_muestra(
            "certificado_retefuente_todos_terceros.pdf", contenido
        )
        assert destino.is_file()
        assert destino.stat().st_size > 1000
