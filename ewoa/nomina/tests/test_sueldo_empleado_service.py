from datetime import date
from decimal import Decimal

import pytest

from ewoa.nomina.errors.errores_nomina import (
    NominaNotFoundError,
    NominaPermissionError,
    NominaValidationError,
)
from ewoa.nomina.models import SueldoEmpleado
from ewoa.nomina.services.sueldo_empleado_service import (
    AumentoMasivoService,
    SueldoEmpleadoService,
)
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
class TestSueldoEmpleadoService:
    def test_crear_sueldo_actualiza_salario_basico(self, nomina_user, contrato_activo):
        nuevo_basico = Decimal("2300000.00")
        sueldo = SueldoEmpleadoService.crear(
            nomina_user,
            {
                "contrato": contrato_activo,
                "fecha": date(2026, 3, 1),
                "basico": nuevo_basico,
            },
        )

        contrato_activo.refresh_from_db()
        assert sueldo.basico == nuevo_basico
        assert contrato_activo.salario_basico == nuevo_basico
        assert SueldoEmpleado.objects.filter(contrato=contrato_activo).count() >= 2

    def test_aumento_masivo_porcentaje(self, nomina_user, contrato_activo):
        anterior = contrato_activo.salario_basico
        resultados = AumentoMasivoService.aplicar(
            nomina_user,
            contrato_ids=[contrato_activo.pk],
            porcentaje=Decimal("10"),
            fecha=date(2026, 4, 1),
        )

        contrato_activo.refresh_from_db()
        esperado = (anterior * Decimal("1.10")).quantize(Decimal("0.01"))
        assert len(resultados) == 1
        assert resultados[0]["salario_nuevo"] == str(esperado)
        assert contrato_activo.salario_basico == esperado

    def test_aumento_masivo_monto_fijo(self, nomina_user, contrato_activo):
        anterior = contrato_activo.salario_basico
        incremento = Decimal("150000.00")

        resultados = AumentoMasivoService.aplicar(
            nomina_user,
            contrato_ids=[contrato_activo.pk],
            monto=incremento,
        )

        contrato_activo.refresh_from_db()
        assert resultados[0]["salario_nuevo"] == str(anterior + incremento)
        assert contrato_activo.salario_basico == anterior + incremento

    def test_aumento_masivo_varios_contratos(self, nomina_user, contrato_catalogos):
        contrato_a = crear_contrato(
            nomina_user,
            crear_empleado(nomina_user, "410100200", nombre1="Ana", apellido1="Uno"),
            contrato_catalogos,
        )
        contrato_b = crear_contrato(
            nomina_user,
            crear_empleado(nomina_user, "420100200", nombre1="Luis", apellido1="Dos"),
            contrato_catalogos,
        )

        resultados = AumentoMasivoService.aplicar(
            nomina_user,
            contrato_ids=[contrato_a.pk, contrato_b.pk],
            porcentaje=Decimal("5"),
        )

        assert len(resultados) == 2
        ids = {item["contrato_id"] for item in resultados}
        assert ids == {contrato_a.pk, contrato_b.pk}

    def test_aumento_masivo_contrato_inexistente(self, nomina_user):
        with pytest.raises(NominaNotFoundError):
            AumentoMasivoService.aplicar(
                nomina_user,
                contrato_ids=[999999],
                porcentaje=Decimal("10"),
            )

    def test_aumento_masivo_rechaza_porcentaje_y_monto(
        self, nomina_user, contrato_activo
    ):
        with pytest.raises(NominaValidationError):
            AumentoMasivoService.aplicar(
                nomina_user,
                contrato_ids=[contrato_activo.pk],
                porcentaje=Decimal("10"),
                monto=Decimal("100000"),
            )

    def test_aumento_masivo_sin_permiso_change_contrato(self, contrato_activo):
        user = UserFactory()
        grant_nomina_permissions(user, "add_sueldoempleado")

        with pytest.raises(NominaPermissionError):
            AumentoMasivoService.aplicar(
                user,
                contrato_ids=[contrato_activo.pk],
                porcentaje=Decimal("10"),
            )
