"""Pruebas de integración API REST — nómina D1."""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.tests.factories import TipoDeIdentificacionFactory
from ewoa.nomina.models import TipoNomina
from ewoa.nomina.tests.conftest import grant_nomina_permissions
from ewoa.nomina.tests.factories import RetiroMotivoFactory, TipoNominaFactory
from ewoa.users.tests.factories import UserFactory

URL_EMPLEADOS = "/api/nomina/empleados/"
URL_TIPOS_NOMINA = "/api/nomina/tipos-nomina/"
URL_AUMENTO_MASIVO = "/api/nomina/sueldos/aumento-masivo/"


@pytest.mark.django_db
class TestNominaAPIEmpleadoOpcionales:
    def test_post_empleado_acepta_null_en_campos_opcionales(
        self, api_client, nomina_user
    ):
        tipo = TipoDeIdentificacionFactory()
        api_client.force_authenticate(user=nomina_user)
        response = api_client.post(
            URL_EMPLEADOS,
            {
                "identificacion": "800100200",
                "nombre1": "Ana",
                "apellido1": "Ruiz",
                "tipo_identificacion": tipo.pk,
                "sexo": None,
                "grupo_sanguineo": None,
                "rh": None,
                "estado_civil": None,
            },
            format="json",
        )

        assert response.status_code == 201, response.data
        assert response.data["sexo"] == ""
        assert response.data["grupo_sanguineo"] == ""
        assert response.data["rh"] == ""
        assert response.data["estado_civil"] == ""


@pytest.mark.django_db
class TestNominaAPIEmpleadoDuplicado:
    def test_post_empleado_duplicado_mensaje_en_espanol(self, api_client, nomina_user):
        tipo = TipoDeIdentificacionFactory()
        payload = {
            "identificacion": "1098765432",
            "nombre1": "Mariana",
            "apellido1": "Prueba",
            "tipo_identificacion": tipo.pk,
        }
        api_client.force_authenticate(user=nomina_user)
        first = api_client.post(URL_EMPLEADOS, payload, format="json")
        assert first.status_code == 201

        duplicate = api_client.post(URL_EMPLEADOS, payload, format="json")
        assert duplicate.status_code == 400
        assert duplicate.data["identificacion"] == [
            "Ya existe un empleado con esa identificación."
        ]


@pytest.mark.django_db
class TestNominaAPIPermissions:
    def test_post_empleado_sin_permiso_retorna_403(self, api_client, user):
        tipo = TipoDeIdentificacionFactory()
        api_client.force_authenticate(user=user)
        response = api_client.post(
            URL_EMPLEADOS,
            {
                "identificacion": "111222333",
                "nombre1": "Sin",
                "apellido1": "Permiso",
                "tipo_identificacion": tipo.pk,
            },
            format="json",
        )

        assert response.status_code == 403

    def test_post_catalogo_tipo_nomina_retorna_405(self, api_client, nomina_user):
        api_client.force_authenticate(user=nomina_user)
        response = api_client.post(
            URL_TIPOS_NOMINA,
            {"descripcion": "Semanal", "numero_periodos_mes": 4, "activo": True},
            format="json",
        )

        assert response.status_code == 405

    def test_get_catalogo_tipo_nomina_ok(self, api_client, nomina_user):
        TipoNominaFactory(descripcion="Mensual API")
        api_client.force_authenticate(user=nomina_user)

        response = api_client.get(URL_TIPOS_NOMINA)

        assert response.status_code == 200
        assert TipoNomina.objects.filter(descripcion="Mensual API").exists()


@pytest.mark.django_db
class TestNominaAPIContrato:
    def test_get_contrato_listo(self, api_client, nomina_user, contrato_activo):
        grant_nomina_permissions(nomina_user, "view_contratoempleado")
        api_client.force_authenticate(user=nomina_user)
        url = f"/api/nomina/contratos/{contrato_activo.pk}/listo/"

        response = api_client.get(url)

        assert response.status_code == 200
        assert response.data["listo"] is True
        assert response.data["faltantes"] == []

    def test_get_contrato_listo_incompleto(
        self, api_client, nomina_user, contrato_catalogos
    ):
        from ewoa.nomina.services.contrato_empleado_service import (
            ContratoEmpleadoService,
        )
        from ewoa.nomina.tests.conftest import build_contrato_payload, crear_empleado

        grant_nomina_permissions(nomina_user, "view_contratoempleado")
        empleado = crear_empleado(nomina_user, "210100200")
        payload = build_contrato_payload(
            empleado, contrato_catalogos, entidades_listo=False
        )
        contrato = ContratoEmpleadoService.crear(nomina_user, payload)

        api_client.force_authenticate(user=nomina_user)
        response = api_client.get(f"/api/nomina/contratos/{contrato.pk}/listo/")

        assert response.status_code == 200
        assert response.data["listo"] is False
        assert len(response.data["faltantes"]) >= 4


@pytest.mark.django_db
class TestNominaAPIAumentoMasivo:
    def test_post_aumento_masivo(self, api_client, nomina_user, contrato_activo):
        grant_nomina_permissions(
            nomina_user,
            "add_sueldoempleado",
            "change_contratoempleado",
        )
        api_client.force_authenticate(user=nomina_user)
        anterior = contrato_activo.salario_basico

        response = api_client.post(
            URL_AUMENTO_MASIVO,
            {
                "contrato_ids": [contrato_activo.pk],
                "porcentaje": "10",
                "fecha": "2026-05-01",
            },
            format="json",
        )

        assert response.status_code == 200
        assert len(response.data["data"]) == 1
        contrato_activo.refresh_from_db()
        esperado = (anterior * Decimal("1.10")).quantize(Decimal("0.01"))
        assert contrato_activo.salario_basico == esperado

    def test_post_aumento_masivo_sin_permiso(self, api_client, user, contrato_activo):
        api_client.force_authenticate(user=user)
        response = api_client.post(
            URL_AUMENTO_MASIVO,
            {"contrato_ids": [contrato_activo.pk], "porcentaje": "10"},
            format="json",
        )

        assert response.status_code == 403


URL_RETIRAR = "/api/nomina/contratos/{id}/retirar/"


@pytest.mark.django_db
class TestNominaAPIRetirarContrato:
    def test_post_retirar(self, api_client, nomina_user, contrato_activo):
        motivo = RetiroMotivoFactory()
        api_client.force_authenticate(user=nomina_user)
        salario = contrato_activo.salario_basico
        response = api_client.post(
            URL_RETIRAR.format(id=contrato_activo.pk),
            {
                "fecha_retiro": "2026-09-01",
                "retiro_motivo": motivo.pk,
                "observaciones": "Renuncia",
                "salario_basico": "1",
            },
            format="json",
        )

        assert response.status_code == 200, response.data
        assert response.data["estado_contrato"] == "Retirado"
        assert response.data["fecha_retiro"] == "2026-09-01"
        assert (
            response.data["tipo_nomina_desc"] == contrato_activo.tipo_nomina.descripcion
        )
        assert (
            response.data["tipo_contrato_desc"]
            == contrato_activo.tipo_contrato.descripcion
        )
        contrato_activo.refresh_from_db()
        assert contrato_activo.salario_basico == salario
        assert contrato_activo.observaciones == "Renuncia"

    def test_post_retirar_sin_permiso(self, api_client, user, contrato_activo):
        motivo = RetiroMotivoFactory()
        api_client.force_authenticate(user=user)
        response = api_client.post(
            URL_RETIRAR.format(id=contrato_activo.pk),
            {"fecha_retiro": "2026-09-01", "retiro_motivo": motivo.pk},
            format="json",
        )
        assert response.status_code == 403
