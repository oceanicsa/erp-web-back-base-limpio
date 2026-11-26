"""Orden por defecto de los catálogos del formulario de contrato."""

# pylint: disable=redefined-outer-name

import pytest

from ewoa.nomina.tests.conftest import grant_nomina_permissions
from ewoa.nomina.tests.factories import (
    EntidadNominaFactory,
    TipoContratoFactory,
    TipoCotizanteFactory,
    TipoNominaFactory,
)


def _filas(response):
    data = response.data
    if isinstance(data, dict) and "results" in data:
        return data["results"]
    return data


def _indice(filas, campo, valor):
    for indice, fila in enumerate(filas):
        if fila[campo] == valor:
            return indice
    raise AssertionError(f"No está {campo}={valor}")


@pytest.mark.django_db
class TestCatalogosContratoOrden:
    def test_tipos_contrato_por_descripcion(self, api_client, nomina_user):
        grant_nomina_permissions(nomina_user, "view_tipocontrato")
        TipoContratoFactory(descripcion="Aprendizaje QA orden")
        TipoContratoFactory(descripcion="Zona temporal QA orden")
        api_client.force_authenticate(user=nomina_user)

        response = api_client.get(
            "/api/nomina/tipos-contrato/",
            {"page_size": 100},
        )

        assert response.status_code == 200, response.data
        filas = _filas(response)
        assert _indice(filas, "descripcion", "Aprendizaje QA orden") < _indice(
            filas, "descripcion", "Zona temporal QA orden"
        )

    def test_tipos_contrato_respeta_ordering_del_cliente(
        self, api_client, nomina_user
    ):
        grant_nomina_permissions(nomina_user, "view_tipocontrato")
        TipoContratoFactory(descripcion="Aprendizaje QA reverso")
        TipoContratoFactory(descripcion="Zona temporal QA reverso")
        api_client.force_authenticate(user=nomina_user)

        response = api_client.get(
            "/api/nomina/tipos-contrato/",
            {"page_size": 100, "ordering": "-descripcion"},
        )

        assert response.status_code == 200, response.data
        filas = _filas(response)
        assert _indice(filas, "descripcion", "Zona temporal QA reverso") < _indice(
            filas, "descripcion", "Aprendizaje QA reverso"
        )

    def test_tipos_nomina_por_descripcion(self, api_client, nomina_user):
        TipoNominaFactory(descripcion="Mensual QA orden")
        TipoNominaFactory(descripcion="Quincenal QA orden")
        api_client.force_authenticate(user=nomina_user)

        response = api_client.get(
            "/api/nomina/tipos-nomina/",
            {"page_size": 100},
        )

        assert response.status_code == 200, response.data
        filas = _filas(response)
        assert _indice(filas, "descripcion", "Mensual QA orden") < _indice(
            filas, "descripcion", "Quincenal QA orden"
        )

    def test_tipos_cotizante_por_codigo(self, api_client, nomina_user):
        grant_nomina_permissions(nomina_user, "view_tipocotizante")
        TipoCotizanteFactory(codigo="81", descripcion="Cotizante codigo 81")
        TipoCotizanteFactory(codigo="82", descripcion="Cotizante codigo 82")
        api_client.force_authenticate(user=nomina_user)

        response = api_client.get(
            "/api/nomina/tipos-cotizante/",
            {"page_size": 100},
        )

        assert response.status_code == 200, response.data
        filas = _filas(response)
        assert _indice(filas, "codigo", "81") < _indice(filas, "codigo", "82")

    def test_entidades_por_descripcion(self, api_client, nomina_user):
        grant_nomina_permissions(nomina_user, "view_entidadnomina")
        EntidadNominaFactory(
            descripcion="Compensar QA orden",
            es_eps=True,
            es_afp=True,
            es_ccf=True,
            es_arl=True,
            es_cesantias=True,
        )
        EntidadNominaFactory(
            descripcion="Sura QA orden",
            es_eps=True,
            es_afp=True,
            es_ccf=True,
            es_arl=True,
            es_cesantias=True,
        )
        api_client.force_authenticate(user=nomina_user)

        response = api_client.get(
            "/api/nomina/entidades/",
            {"page_size": 100},
        )

        assert response.status_code == 200, response.data
        filas = _filas(response)
        assert _indice(filas, "descripcion", "Compensar QA orden") < _indice(
            filas, "descripcion", "Sura QA orden"
        )
