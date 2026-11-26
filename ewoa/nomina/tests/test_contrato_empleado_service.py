from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import (
    NominaContratoActivoError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.nomina.models import ContratoEmpleado, EstadoContratoChoices
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.tests.conftest import (
    build_contrato_payload,
    crear_contrato,
    crear_empleado,
)
from ewoa.nomina.tests.factories import EmpleadoFactory, RetiroMotivoFactory
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
class TestContratoEmpleadoService:
    def test_obtener_estado_listo_sin_entidades(self, nomina_user, contrato_catalogos):
        empleado = crear_empleado(nomina_user, "700100200")
        payload = build_contrato_payload(
            empleado, contrato_catalogos, entidades_listo=False
        )
        contrato = ContratoEmpleadoService.crear(nomina_user, payload)

        estado = ContratoEmpleadoService.obtener_estado_listo(contrato)

        assert estado["listo"] is False
        assert "EPS" in estado["faltantes"]
        assert "AFP" in estado["faltantes"]
        assert "caja de compensación" in estado["faltantes"]
        assert "riesgo ARL" in estado["faltantes"]
        assert "fondo de cesantías" in estado["faltantes"]

    def test_obtener_estado_listo_completo(self, contrato_activo):
        estado = ContratoEmpleadoService.obtener_estado_listo(contrato_activo)

        assert estado == {"listo": True, "faltantes": []}

    def test_reingreso_tras_retiro(self, nomina_user, contrato_catalogos):
        empleado = crear_empleado(nomina_user, "600100200")
        primer = crear_contrato(nomina_user, empleado, contrato_catalogos)
        motivo = RetiroMotivoFactory(descripcion="Reingreso QA")
        ContratoEmpleadoService.actualizar(
            nomina_user,
            primer.pk,
            {
                "estado_contrato": EstadoContratoChoices.RETIRADO,
                "fecha_retiro": date(2026, 6, 30),
                "retiro_motivo": motivo,
            },
            partial=True,
        )

        segundo = crear_contrato(
            nomina_user,
            empleado,
            contrato_catalogos,
            salario_basico=Decimal("2500000.00"),
        )

        assert segundo.pk != primer.pk
        assert ContratoEmpleado.objects.filter(empleado=empleado).count() == 2
        assert (
            ContratoEmpleado.objects.filter(
                empleado=empleado, estado_contrato=EstadoContratoChoices.ACTIVO
            ).count()
            == 1
        )

    def test_segundo_contrato_activo_rechazado(
        self, nomina_user, contrato_activo, contrato_catalogos
    ):
        payload = build_contrato_payload(contrato_activo.empleado, contrato_catalogos)

        with pytest.raises(NominaContratoActivoError):
            ContratoEmpleadoService.crear(nomina_user, payload)

    def test_modalidad_remoto_persistida(self, nomina_user, contrato_catalogos):
        empleado = crear_empleado(nomina_user, "500100200")
        contrato = crear_contrato(
            nomina_user,
            empleado,
            contrato_catalogos,
            modalidad_remoto=True,
        )

        assert contrato.modalidad_remoto is True
        contrato.refresh_from_db()
        assert contrato.modalidad_remoto is True

    def test_crear_sin_permiso_lanza_error(self, contrato_catalogos):
        user = UserFactory()
        empleado = EmpleadoFactory()
        payload = build_contrato_payload(empleado, contrato_catalogos)

        with pytest.raises(NominaPermissionError):
            ContratoEmpleadoService.crear(user, payload)

    def test_crear_genera_historial_sueldo_inicial(self, contrato_activo):
        sueldos = contrato_activo.sueldos.order_by("fecha")
        assert sueldos.count() == 1
        inicial = sueldos.first()
        assert inicial.fecha == contrato_activo.fecha_ingreso
        assert inicial.basico == contrato_activo.salario_basico

    def test_crear_sin_salario_nombra_el_basico(
        self, nomina_user, contrato_catalogos
    ):
        empleado = crear_empleado(nomina_user, "900100277")
        payload = build_contrato_payload(empleado, contrato_catalogos)
        payload["salario_basico"] = None
        with pytest.raises(NominaRequiredFieldError) as exc:
            ContratoEmpleadoService.crear(nomina_user, payload)
        assert exc.value.detail["message"] == "El salario básico es obligatorio"
        assert _campo_error(exc.value) == "salario_basico"


def _campo_error(exc) -> str:
    return exc.detail["errors"][0]["field"]


@pytest.mark.django_db
class TestRetirarContrato:
    def test_retirar_contrato_activo(self, nomina_user, contrato_activo):
        motivo = RetiroMotivoFactory(descripcion="Renuncia QA")
        contrato = ContratoEmpleadoService.retirar(
            nomina_user,
            contrato_activo.pk,
            {
                "fecha_retiro": date(2026, 9, 1),
                "retiro_motivo": motivo,
                "observaciones": "Sale por renuncia",
            },
        )
        contrato.refresh_from_db()
        assert contrato.estado_contrato == EstadoContratoChoices.RETIRADO
        assert contrato.fecha_retiro == date(2026, 9, 1)
        assert contrato.retiro_motivo_id == motivo.pk
        assert contrato.observaciones == "Sale por renuncia"

    def test_retirar_sin_observaciones_deja_vacio(self, nomina_user, contrato_activo):
        motivo = RetiroMotivoFactory()
        contrato_activo.observaciones = "previas"
        contrato_activo.save(update_fields=["observaciones"])
        ContratoEmpleadoService.retirar(
            nomina_user,
            contrato_activo.pk,
            {"fecha_retiro": date(2026, 9, 1), "retiro_motivo": motivo},
        )
        contrato_activo.refresh_from_db()
        assert contrato_activo.observaciones == ""

    def test_retirar_permite_reingreso(
        self, nomina_user, contrato_activo, contrato_catalogos
    ):
        motivo = RetiroMotivoFactory()
        ContratoEmpleadoService.retirar(
            nomina_user,
            contrato_activo.pk,
            {"fecha_retiro": date(2026, 6, 30), "retiro_motivo": motivo},
        )
        segundo = crear_contrato(
            nomina_user,
            contrato_activo.empleado,
            contrato_catalogos,
            salario_basico=Decimal("2500000.00"),
        )
        assert segundo.pk != contrato_activo.pk
        assert (
            ContratoEmpleado.objects.filter(
                empleado=contrato_activo.empleado,
                estado_contrato=EstadoContratoChoices.ACTIVO,
            ).count()
            == 1
        )

    def test_retirar_rechaza_no_activo(self, nomina_user, contrato_activo):
        motivo = RetiroMotivoFactory()
        ContratoEmpleadoService.retirar(
            nomina_user,
            contrato_activo.pk,
            {"fecha_retiro": date(2026, 9, 1), "retiro_motivo": motivo},
        )
        with pytest.raises(NominaValidationError) as exc:
            ContratoEmpleadoService.retirar(
                nomina_user,
                contrato_activo.pk,
                {"fecha_retiro": date(2026, 9, 2), "retiro_motivo": motivo},
            )
        assert _campo_error(exc.value) == "estado_contrato"

    def test_retirar_fecha_antes_de_ingreso(self, nomina_user, contrato_activo):
        motivo = RetiroMotivoFactory()
        with pytest.raises(NominaValidationError) as exc:
            ContratoEmpleadoService.retirar(
                nomina_user,
                contrato_activo.pk,
                {"fecha_retiro": date(2025, 12, 1), "retiro_motivo": motivo},
            )
        assert _campo_error(exc.value) == "fecha_retiro"

    def test_retirar_motivo_inactivo(self, nomina_user, contrato_activo):
        motivo = RetiroMotivoFactory(activo=False)
        with pytest.raises(NominaValidationError) as exc:
            ContratoEmpleadoService.retirar(
                nomina_user,
                contrato_activo.pk,
                {"fecha_retiro": date(2026, 9, 1), "retiro_motivo": motivo},
            )
        assert _campo_error(exc.value) == "retiro_motivo"

    def test_retirar_sin_permiso(self, contrato_activo):
        user = UserFactory()
        motivo = RetiroMotivoFactory()
        with pytest.raises(NominaPermissionError):
            ContratoEmpleadoService.retirar(
                user,
                contrato_activo.pk,
                {"fecha_retiro": date(2026, 9, 1), "retiro_motivo": motivo},
            )

    def test_actualizar_retirado_sin_fecha_motivo_rechazado(
        self, nomina_user, contrato_activo
    ):
        with pytest.raises(NominaRequiredFieldError):
            ContratoEmpleadoService.actualizar(
                nomina_user,
                contrato_activo.pk,
                {"estado_contrato": EstadoContratoChoices.RETIRADO},
                partial=True,
            )

    def test_actualizar_activo_con_fecha_y_motivo_pasa_a_retirado(
        self, nomina_user, contrato_activo
    ):
        motivo = RetiroMotivoFactory()
        ContratoEmpleadoService.actualizar(
            nomina_user,
            contrato_activo.pk,
            {
                "fecha_retiro": date(2026, 9, 1),
                "retiro_motivo": motivo,
            },
            partial=True,
        )
        contrato_activo.refresh_from_db()
        assert contrato_activo.estado_contrato == EstadoContratoChoices.RETIRADO
        assert contrato_activo.fecha_retiro == date(2026, 9, 1)
