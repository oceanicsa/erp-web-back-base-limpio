import re

import pytest

from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.tests.factories import (
    PlanDeCuentasFactory,
    TipoInventarioRetencionCuentaContableFactory,
)
from ewoa.inventory.tests.factories import GrupoFactory

URL = "/api/contabilidad/tipo-inventario-retencion-cuenta-contable/"


def _pdf_page_size(pdf_bytes: bytes) -> tuple[float, float]:
    """Extrae width/height del MediaBox de la primera página."""
    match = re.search(
        rb"/MediaBox\s*\[\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s*\]",
        pdf_bytes,
    )
    assert match, "No se encontró MediaBox en el PDF"
    x0, y0, x1, y1 = (float(match.group(i)) for i in range(1, 5))
    return (x1 - x0), (y1 - y0)


def test_obtener_columnas_exportar():
    columnas = TipoInventarioRetencionCuentaContable.obtener_columnas_exportar()
    llaves = [col.llave for col in columnas]
    assert llaves == [
        "grupo_desc",
        "concepto_retencion_desc",
        "clase_documento_desc",
        "cuenta_retefuente_declarante_cuenta",
        "cuenta_retefuente_no_declarante_cuenta",
        "cuenta_reteica_declarante_cuenta",
        "cuenta_reteica_no_declarante_cuenta",
        "created_at",
    ]
    assert sum(col.ancho_porcentaje or 0 for col in columnas) == 100
    assert all(col.ancho_porcentaje and col.ancho_porcentaje > 0 for col in columnas)


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoInventarioRetencionCuentaContableFactory()
    response = api_client.get(f"{URL}exportar/")
    assert response.status_code == 200
    assert (
        response["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def _leer_pdf_bytes(response) -> bytes:
    return b"".join(response.streaming_content)


@pytest.mark.django_db
def test_imprimir_retorna_pdf(api_client, admin):
    api_client.force_authenticate(user=admin)
    TipoInventarioRetencionCuentaContableFactory()
    response = api_client.get(f"{URL}imprimir/")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    pdf = _leer_pdf_bytes(response)
    assert pdf[:4] == b"%PDF"


@pytest.mark.django_db
def test_imprimir_orientacion_vertical_por_defecto(api_client, admin):
    """El PDF de listado debe salir en vertical, no apaisado."""
    api_client.force_authenticate(user=admin)
    TipoInventarioRetencionCuentaContableFactory()
    response = api_client.get(f"{URL}imprimir/")
    assert response.status_code == 200
    width, height = _pdf_page_size(_leer_pdf_bytes(response))
    assert height > width, "Se esperaba orientación vertical (retrato)"


@pytest.mark.django_db
def test_update_ok(api_client, admin):
    api_client.force_authenticate(user=admin)
    registro = TipoInventarioRetencionCuentaContableFactory()
    nueva_cuenta = PlanDeCuentasFactory(
        cuenta_contable="236510",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    nuevo_tipo = GrupoFactory(activo=True)
    response = api_client.put(
        f"{URL}{registro.clase_documento}/",
        {
            "grupos_producto": [
                {
                    "grupo_producto": nuevo_tipo.id,
                    "concepto_retencion": registro.concepto_retencion_id,
                    "cuenta_retefuente_declarante": nueva_cuenta.id,
                    "cuenta_retefuente_no_declarante": nueva_cuenta.id,
                    "cuenta_reteica_declarante": nueva_cuenta.id,
                    "cuenta_reteica_no_declarante": nueva_cuenta.id,
                }
            ]
        },
        format="json",
    )
    assert response.status_code == 200, response.data
    item = response.data["data"]["grupos_producto"][0]
    assert item["grupo_producto"] == nuevo_tipo.id
    assert item["concepto_retencion"] == registro.concepto_retencion_id
    assert item["cuenta_retefuente_declarante"] == nueva_cuenta.id
