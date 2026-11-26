"""Exportación Excel / PDF — listado activos fijos depreciables."""

import pytest

from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.tests.factories import ActivoFijoDepreciacionFactory

URL_EXPORTAR = "/api/contabilidad/depreciaciones/activos-fijos/exportar/"
URL_IMPRIMIR = "/api/contabilidad/depreciaciones/activos-fijos/imprimir/"


def test_obtener_columnas_exportar():
    columnas = ActivoFijoDepreciacion.obtener_columnas_exportar()
    llaves = {col.llave for col in columnas}
    assert llaves == {
        "descripcion",
        "regla_depreciacion.descripcion",
        "valor_inicial",
        "valor_libros",
        "meses_depreciacion_texto",
        "get_metodo_depreciacion_display",
        "get_estado_display",
    }


@pytest.mark.django_db
def test_exportar_retorna_excel(api_client, admin):
    api_client.force_authenticate(user=admin)
    ActivoFijoDepreciacionFactory(descripcion="Mesa oficina")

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
    ActivoFijoDepreciacionFactory(descripcion="Portátil Lenovo")

    response = api_client.get(URL_IMPRIMIR)

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0
