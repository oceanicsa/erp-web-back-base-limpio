# pylint: disable=redefined-outer-name
"""Excel y PDF de préstamos, embargos, provisiones y listados afines."""

import io
import zipfile
from decimal import Decimal

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.nomina.models import (
    Embargo,
    ModoEmbargo,
    Prestamo,
    ProvisionMovimiento,
    TipoProvisionMovimiento,
)
from ewoa.nomina.tests.conftest import crear_empleado, grant_nomina_permissions

URL_PRESTAMOS = "/api/nomina/prestamos/"
URL_EMBARGOS = "/api/nomina/embargos/"
URL_PROVISIONES = "/api/nomina/provisiones/"
URL_COSTO = "/api/nomina/costo-empleador/"


def _cuerpo(response) -> bytes:
    if getattr(response, "streaming_content", None) is not None:
        return b"".join(response.streaming_content)
    return response.content


def _texto_xlsx(contenido: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
        partes = [
            archivo.read(nombre).decode("utf-8", "ignore")
            for nombre in archivo.namelist()
            if nombre.endswith(".xml")
        ]
    return "".join(partes)


@pytest.fixture
def usuario_liquidar(nomina_user):
    return grant_nomina_permissions(nomina_user, "liquidar")


@pytest.mark.django_db
def test_exportar_prestamo_escribe_si_en_lugar_de_true(api_client, usuario_liquidar):
    empleado = crear_empleado(usuario_liquidar, "300100299", apellido1="Activo")
    Prestamo.objects.create(
        empleado=empleado,
        monto=Decimal("200000"),
        saldo=Decimal("150000"),
        cuota=Decimal("50000"),
        activo=True,
    )
    api_client.force_authenticate(user=usuario_liquidar)

    excel = api_client.get(f"{URL_PRESTAMOS}exportar/")
    pdf = api_client.get(f"{URL_PRESTAMOS}imprimir/")

    assert excel.status_code == 200, excel.content[:200]
    assert pdf.status_code == 200
    assert _cuerpo(pdf).startswith(b"%PDF")
    texto = _texto_xlsx(excel.content)
    assert "Sí" in texto
    assert "Activo" in texto
    assert ">true<" not in texto.lower()


@pytest.mark.django_db
def test_exportar_embargo_incluye_el_modo_legible(api_client, usuario_liquidar):
    empleado = crear_empleado(usuario_liquidar, "300100298")
    Embargo.objects.create(
        empleado=empleado,
        modo=ModoEmbargo.FIJO,
        valor=Decimal("80000"),
        prioridad=1,
        beneficiario=TerceroFactory(),
        activo=False,
    )
    api_client.force_authenticate(user=usuario_liquidar)

    excel = api_client.get(f"{URL_EMBARGOS}exportar/")

    assert excel.status_code == 200, excel.content[:200]
    texto = _texto_xlsx(excel.content)
    assert "Valor fijo" in texto
    assert "No" in texto


@pytest.mark.django_db
def test_exportar_provisiones_y_listados_afines(api_client, usuario_liquidar):
    empleado = crear_empleado(usuario_liquidar, "300100297")
    ProvisionMovimiento.objects.create(
        empleado=empleado,
        codigo="VACACIONES_PROV",
        tipo=TipoProvisionMovimiento.CAUSACION,
        anio=2026,
        mes=2,
        valor=Decimal("1000"),
    )
    api_client.force_authenticate(user=usuario_liquidar)

    provisiones = api_client.get(f"{URL_PROVISIONES}exportar/")
    costo = api_client.get(f"{URL_COSTO}exportar/", {"anio": 2026, "mes": 2})
    invalido = api_client.get(f"{URL_COSTO}imprimir/")
    dotacion = api_client.get("/api/nomina/dotacion/exportar/")
    novedades = api_client.get("/api/nomina/novedades-pila/imprimir/")

    assert provisiones.status_code == 200
    assert "Vacaciones" in _texto_xlsx(provisiones.content)
    assert costo.status_code == 200
    assert invalido.status_code == 400
    assert dotacion.status_code == 200
    assert novedades.status_code == 200
    assert _cuerpo(novedades).startswith(b"%PDF")
