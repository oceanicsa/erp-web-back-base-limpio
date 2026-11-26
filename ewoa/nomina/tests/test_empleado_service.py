from datetime import date

import pytest

from ewoa.common.models.tercero import Tercero
from ewoa.common.tests.factories import TipoDeIdentificacionFactory
from ewoa.nomina.errors.errores_nomina import (
    NominaContratoActivoError,
    NominaDuplicateError,
    NominaInUseError,
    NominaPermissionError,
)
from ewoa.nomina.models import ContratoEmpleado, Empleado, EstadoContratoChoices
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.services.empleado_service import EmpleadoService
from ewoa.nomina.tests.conftest import build_contrato_payload, grant_nomina_permissions
from ewoa.nomina.tests.factories import (
    EmpleadoFactory,
    TipoContratoFactory,
    TipoCotizanteFactory,
    TipoNominaFactory,
)
from ewoa.users.tests.factories import UserFactory


def test_nombre_completo_une_apellidos_y_nombres():
    assert (
        EmpleadoService.compute_nombre_completo("Pérez", "García", "Juan", "Carlos")
        == "Pérez García Juan Carlos"
    )
    assert (
        EmpleadoService.compute_nombre_completo("Pérez", None, "Juan", "")
        == "Pérez Juan"
    )
    assert EmpleadoService.compute_nombre_completo("", "", "Ana", None) == "Ana"


@pytest.mark.django_db
class TestEmpleadoService:
    def test_identificacion_unica_en_empleado(self, nomina_user):
        tipo = TipoDeIdentificacionFactory()
        EmpleadoService.crear(
            nomina_user,
            {
                "identificacion": "1234567890",
                "nombre1": "Juan",
                "apellido1": "Pérez",
                "tipo_identificacion": tipo,
            },
        )
        with pytest.raises(NominaDuplicateError):
            EmpleadoService.crear(
                nomina_user,
                {
                    "identificacion": "1.234.567.890",
                    "nombre1": "Luis",
                    "apellido1": "Gómez",
                    "tipo_identificacion": tipo,
                },
            )
        assert Empleado.objects.filter(identificacion="1234567890").count() == 1
        empleado = Empleado.objects.get(identificacion="1234567890")
        assert empleado.nombre_completo == "Pérez Juan"
        assert empleado.tercero_id is not None

    def test_crear_empleado_campos_opcionales(self, nomina_user):
        tipo = TipoDeIdentificacionFactory()
        empleado = EmpleadoService.crear(
            nomina_user,
            {
                "identificacion": "9988776655",
                "nombre1": "Laura",
                "apellido1": "Mesa",
                "tipo_identificacion": tipo,
            },
        )

        assert empleado.sexo in (None, "")
        assert empleado.rh in (None, "")
        assert empleado.nombre_completo == "Mesa Laura"

    def test_crear_sin_permiso_lanza_error(self):
        user = UserFactory()
        tipo = TipoDeIdentificacionFactory()

        with pytest.raises(NominaPermissionError):
            EmpleadoService.crear(
                user,
                {
                    "identificacion": "5544332211",
                    "nombre1": "Pedro",
                    "apellido1": "Silva",
                    "tipo_identificacion": tipo,
                },
            )

    def test_actualizar_propaga_tercero(self, nomina_user):
        tipo = TipoDeIdentificacionFactory()
        empleado = EmpleadoService.crear(
            nomina_user,
            {
                "identificacion": "1122334455",
                "nombre1": "María",
                "apellido1": "Torres",
                "tipo_identificacion": tipo,
            },
        )
        tercero_id = empleado.tercero_id

        actualizado = EmpleadoService.actualizar(
            nomina_user,
            empleado.pk,
            {"nombre2": "Elena"},
            partial=True,
        )

        assert actualizado.nombre_completo == "Torres María Elena"
        tercero = Tercero.objects.get(pk=tercero_id)
        assert tercero.nombre_2 == "Elena"

    def test_actualizar_usa_atomic_tenant(self):
        wrapped = EmpleadoService.actualizar.__func__
        assert getattr(wrapped, "__wrapped__", None) is not None

    def test_eliminar_empleado_con_contratos_rechazado(
        self, nomina_user, contrato_catalogos
    ):
        empleado = EmpleadoService.crear(
            nomina_user,
            {
                "identificacion": "6677889900",
                "nombre1": "Diego",
                "apellido1": "Vega",
                "tipo_identificacion": TipoDeIdentificacionFactory(),
            },
        )
        payload = build_contrato_payload(empleado, contrato_catalogos)
        ContratoEmpleadoService.crear(nomina_user, payload)

        with pytest.raises(NominaInUseError):
            EmpleadoService.eliminar(nomina_user, empleado.pk)


@pytest.mark.django_db
class TestContratoActivoEmpleado:
    def test_un_solo_contrato_activo_por_empleado(self, nomina_user):
        from decimal import Decimal

        empleado = EmpleadoFactory()
        tipo_nomina = TipoNominaFactory()
        tipo_contrato = TipoContratoFactory()
        tipo_cotizante = TipoCotizanteFactory()
        payload = {
            "empleado": empleado,
            "fecha_ingreso": date(2026, 1, 15),
            "tipo_nomina": tipo_nomina,
            "tipo_contrato": tipo_contrato,
            "tipo_cotizante": tipo_cotizante,
            "tipo_salario": "Fijo",
            "salario_basico": Decimal("2000000.00"),
            "estado_contrato": EstadoContratoChoices.ACTIVO,
        }
        ContratoEmpleadoService.crear(nomina_user, payload)
        with pytest.raises(NominaContratoActivoError):
            ContratoEmpleadoService.crear(nomina_user, payload)
        assert ContratoEmpleado.objects.filter(empleado=empleado).count() == 1
