import os
from pathlib import Path
from uuid import uuid4

import pytest

from ewoa.contabilidad.models.cierre_contable import CierreContable
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.cierre_contable_service import CierreContableService
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.contabilidad.tests.test_cierre_contable_create import _payload
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/cierre-contable-definir/"
URL_EXPORTAR = f"{URL}exportar/"
URL_IMPRIMIR = f"{URL}imprimir/"
MUESTRAS_DIR = Path("tmp/informes_muestra/cierre_contable")


def _error_code(response):
    return response.data["errors"][0]["code"]


def _crear_cierre_via_servicio(admin, **overrides):
    cuenta_cierre = PlanDeCuentasFactory(
        cuenta_contable=f"59{uuid4().hex[:8]}",
        descripcion="Cuenta cierre base",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_a = PlanDeCuentasFactory(
        cuenta_contable=f"41{uuid4().hex[:8]}",
        descripcion="Cuenta A",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    cuenta_b = PlanDeCuentasFactory(
        cuenta_contable=f"42{uuid4().hex[:8]}",
        descripcion="Cuenta B",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    payload = _payload(
        descripcion=overrides.pop("descripcion", "Cierre exportable"),
        cuenta_contable_cierre=cuenta_cierre.id,
        cuentas_contables_cerrar=overrides.pop(
            "cuentas_contables_cerrar",
            [cuenta_a.id, cuenta_b.id],
        ),
        **overrides,
    )
    return CierreContableService.adicionar(
        user=admin,
        payload=payload,
        validar_permiso=False,
    )


def test_obtener_columnas_exportar():
    columnas = CierreContable.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert llaves == {
        "descripcion",
        "cuenta_de_cierre.cuenta_contable",
        "tipo_comprobante.codigo",
        "activo",
        "created_at",
        "updated_at",
    }


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    _crear_cierre_via_servicio(admin)

    response = api_client.get(URL_EXPORTAR)

    assert response.status_code == 200
    assert (
        response["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in response["Content-Disposition"]
    assert len(response.content) > 0


@pytest.mark.django_db
def test_imprimir_retorna_pdf(api_client, admin):
    api_client.force_authenticate(user=admin)
    _crear_cierre_via_servicio(admin)

    response = api_client.get(URL_IMPRIMIR)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0


@pytest.mark.django_db
@pytest.mark.informe_muestra
def test_imprimir_guarda_pdf_muestra(api_client, admin):
    """
    Genera PDF visual en tmp/informes_muestra/cierre_contable/.

    Ejecutar:
      GUARDAR_INFORMES_MUESTRA=1 pytest \\
        ewoa/contabilidad/tests/test_cierre_contable_export.py::test_imprimir_guarda_pdf_muestra -q
    """
    if os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1":
        pytest.skip("Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF de muestra")

    api_client.force_authenticate(user=admin)
    _crear_cierre_via_servicio(admin, descripcion="Cierre muestra visual 2024")
    _crear_cierre_via_servicio(
        admin, descripcion="Cierre muestra visual inactivo", activo=False
    )

    response = api_client.get(URL_IMPRIMIR)
    assert response.status_code == 200
    contenido = b"".join(response.streaming_content)
    assert contenido[:4] == b"%PDF"

    MUESTRAS_DIR.mkdir(parents=True, exist_ok=True)
    destino = MUESTRAS_DIR / "cierre_contable_definir.pdf"
    destino.write_bytes(contenido)
    assert destino.stat().st_size > 0
    print(f"\nPDF muestra guardado en: {destino.resolve()}")


@pytest.mark.django_db
def test_exportar_sin_registros(api_client, admin):
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL_EXPORTAR)

    assert response.status_code == 200
    assert len(response.content) > 0


@pytest.mark.django_db
def test_imprimir_filtra_por_cuenta_de_cierre(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre = _crear_cierre_via_servicio(admin, descripcion="Cierre filtro A")
    otro = _crear_cierre_via_servicio(admin, descripcion="Cierre filtro B")

    response = api_client.get(
        URL_IMPRIMIR,
        {"cuenta_de_cierre_id": cierre.cuenta_de_cierre_id},
    )

    assert response.status_code == 200
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0

    response_otro = api_client.get(
        URL_IMPRIMIR,
        {"cuenta_de_cierre_id": otro.cuenta_de_cierre_id},
    )
    assert response_otro.status_code == 200


@pytest.mark.django_db
def test_imprimir_filtra_por_cuentas_contables_cerrar(api_client, admin):
    api_client.force_authenticate(user=admin)
    cierre = _crear_cierre_via_servicio(admin, descripcion="Cierre con cuentas")
    cuenta_cerrar_id = cierre.cuentas_cerrar.first().cuenta_contable_cerrar_id

    response = api_client.get(
        URL_IMPRIMIR,
        {"cuentas_contables_cerrar": str(cuenta_cerrar_id)},
    )

    assert response.status_code == 200
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0


@pytest.mark.django_db
def test_imprimir_sin_coincidencias_con_filtros(api_client, admin):
    api_client.force_authenticate(user=admin)
    _crear_cierre_via_servicio(admin)

    response = api_client.get(
        URL_IMPRIMIR,
        {"cuenta_de_cierre_id": 999999999},
    )

    assert response.status_code == 200
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0


@pytest.mark.django_db
def test_exportar_sin_permiso_api(api_client, admin):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    _crear_cierre_via_servicio(admin)

    response = api_client.get(URL_EXPORTAR)

    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"


@pytest.mark.django_db
def test_imprimir_sin_permiso_api(api_client, admin):
    user = UserFactory()
    api_client.force_authenticate(user=user)
    _crear_cierre_via_servicio(admin)

    response = api_client.get(URL_IMPRIMIR)

    assert response.status_code == 403
    assert _error_code(response) == "CIECON_001"
