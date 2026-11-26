"""Export Excel/PDF — proyección de depreciación."""

import pytest

from ewoa.contabilidad.tests.factories import ActivoFijoDepreciacionFactory

URL_EXPORTAR = (
    "/api/contabilidad/depreciaciones/activos-fijos/{id}/exportar-proyeccion/"
)
URL_IMPRIMIR = (
    "/api/contabilidad/depreciaciones/activos-fijos/{id}/imprimir-proyeccion/"
)
URL_SIM_EXPORTAR = "/api/contabilidad/depreciaciones/activos-fijos/proyectar-exportar/"


@pytest.mark.django_db
def test_exportar_proyeccion_activo_excel(api_client, admin):
    activo = ActivoFijoDepreciacionFactory(descripcion="Portátil Lenovo")
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL_EXPORTAR.format(id=activo.id))

    assert response.status_code == 200
    assert (
        response["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(response.content) > 0


@pytest.mark.django_db
def test_imprimir_proyeccion_activo_pdf(api_client, admin):
    activo = ActivoFijoDepreciacionFactory(descripcion="Mesa oficina")
    api_client.force_authenticate(user=admin)

    response = api_client.get(URL_IMPRIMIR.format(id=activo.id))

    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    contenido = b"".join(response.streaming_content)
    assert len(contenido) > 0


@pytest.mark.django_db
def test_exportar_proyeccion_simulacion_excel(api_client, admin):
    activo = ActivoFijoDepreciacionFactory()
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL_SIM_EXPORTAR,
        {
            "activo_fijo_id": activo.activo_fijo_id,
            "regla_depreciacion_id": activo.regla_depreciacion_id,
            "descripcion": "Simulación export",
            "valor_inicial": str(activo.valor_inicial),
            "valor_residual": str(activo.valor_residual),
            "vida_util_meses": activo.vida_util_meses,
            "metodo_depreciacion": activo.metodo_depreciacion,
            "fecha_adquisicion": activo.fecha_adquisicion.isoformat(),
        },
        format="json",
    )

    assert response.status_code == 200
    assert len(response.content) > 0
