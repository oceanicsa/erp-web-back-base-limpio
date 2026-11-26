"""
Fixtures compartidas para pruebas del módulo nómina.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.tests.factories import TipoDeIdentificacionFactory
from ewoa.nomina.models import ContratoEmpleado, EstadoContratoChoices, TipoCotizante
from ewoa.nomina.models.contrato import TipoSalarioChoices
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.services.empleado_service import EmpleadoService
from ewoa.nomina.tests.factories import (
    EntidadNominaFactory,
    RiesgoArlFactory,
    TipoContratoFactory,
    TipoNominaFactory,
)
from ewoa.users.tests.factories import UserFactory

# pylint: disable=redefined-outer-name


NOMINA_PERMISOS = (
    "add_empleado",
    "change_empleado",
    "view_empleado",
    "delete_empleado",
    "add_contratoempleado",
    "change_contratoempleado",
    "view_contratoempleado",
    "delete_contratoempleado",
    "add_sueldoempleado",
    "change_sueldoempleado",
    "view_sueldoempleado",
    "delete_sueldoempleado",
    "add_retiromotivo",
    "change_retiromotivo",
    "view_retiromotivo",
    "delete_retiromotivo",
    "view_tiponomina",
    "add_tiponomina",
)


def grant_nomina_permissions(user, *codenames):
    """
    Asigna permisos Django del app nomina al usuario.
    """
    for codename in codenames:
        perm = Permission.objects.get(
            codename=codename, content_type__app_label="nomina"
        )
        user.user_permissions.add(perm)
    return user


@pytest.fixture(autouse=True)
def _bypass_plan_nomina_en_tests(monkeypatch):
    """
    API nómina exige plan activo y módulo 6; en pytest no hay sesión de login.
    """
    monkeypatch.setattr(
        "ewoa.core.permissions.plan_permissions.PlanActivoPermission.has_permission",
        lambda self, request, view: True,
    )
    monkeypatch.setattr(
        (
            "ewoa.core.permissions.plan_permissions."
            "RequireModuloNominaPermission.has_permission"
        ),
        lambda self, request, view: True,
    )


@pytest.fixture
def nomina_user(db):
    user = UserFactory()
    grant_nomina_permissions(user, *NOMINA_PERMISOS)
    return user


@pytest.fixture
def contrato_catalogos(db):
    return {
        "tipo_nomina": TipoNominaFactory(),
        "tipo_contrato": TipoContratoFactory(),
        "tipo_cotizante": TipoCotizante.objects.get_or_create(
            codigo="01",
            defaults={
                "descripcion": "Dependiente prueba",
                "activo": True,
            },
        )[0],
        "entidad_eps": EntidadNominaFactory(
            es_eps=True,
            es_afp=False,
            es_cesantias=False,
            es_arl=False,
            es_ccf=False,
        ),
        "entidad_afp": EntidadNominaFactory(
            es_eps=False,
            es_afp=True,
            es_cesantias=False,
            es_arl=False,
            es_ccf=False,
        ),
        "entidad_cesantia": EntidadNominaFactory(
            es_eps=False,
            es_afp=False,
            es_cesantias=True,
            es_arl=False,
            es_ccf=False,
        ),
        "entidad_ccf": EntidadNominaFactory(
            es_eps=False,
            es_afp=False,
            es_cesantias=False,
            es_arl=False,
            es_ccf=True,
        ),
        "riesgo_arl": RiesgoArlFactory(),
    }


def build_contrato_payload(  # pylint: disable=too-many-arguments
    empleado,
    catalogos,
    *,
    estado_contrato=EstadoContratoChoices.ACTIVO,
    salario_basico=Decimal("2000000.00"),
    modalidad_remoto=False,
    entidades_listo=True,
    tipo_salario=TipoSalarioChoices.FIJO,
    fecha_ingreso=date(2026, 1, 15),
):
    payload = {
        "empleado": empleado,
        "fecha_ingreso": fecha_ingreso,
        "tipo_nomina": catalogos["tipo_nomina"],
        "tipo_contrato": catalogos["tipo_contrato"],
        "tipo_cotizante": catalogos["tipo_cotizante"],
        "tipo_salario": tipo_salario,
        "salario_basico": salario_basico,
        "estado_contrato": estado_contrato,
        "modalidad_remoto": modalidad_remoto,
    }
    if entidades_listo:
        payload.update(
            {
                "entidad_eps": catalogos["entidad_eps"],
                "entidad_afp": catalogos["entidad_afp"],
                "entidad_cesantia": catalogos["entidad_cesantia"],
                "entidad_ccf": catalogos["entidad_ccf"],
                "riesgo_arl": catalogos["riesgo_arl"],
            }
        )
    return payload


@pytest.fixture
def empleado_creado(nomina_user):
    tipo = TipoDeIdentificacionFactory()
    return EmpleadoService.crear(
        nomina_user,
        {
            "identificacion": "900100200",
            "nombre1": "Ana",
            "apellido1": "López",
            "tipo_identificacion": tipo,
        },
    )


@pytest.fixture
def contrato_activo(nomina_user, empleado_creado, contrato_catalogos):
    payload = build_contrato_payload(empleado_creado, contrato_catalogos)
    return ContratoEmpleadoService.crear(nomina_user, payload)


def crear_empleado(
    user,
    identificacion: str = "800100200",
    *,
    nombre1: str = "Carlos",
    apellido1: str = "Ruiz",
):
    tipo = TipoDeIdentificacionFactory()
    return EmpleadoService.crear(
        user,
        {
            "identificacion": identificacion,
            "nombre1": nombre1,
            "apellido1": apellido1,
            "tipo_identificacion": tipo,
        },
    )


def crear_contrato(user, empleado, catalogos, **kwargs) -> ContratoEmpleado:
    payload = build_contrato_payload(empleado, catalogos, **kwargs)
    return ContratoEmpleadoService.crear(user, payload)
