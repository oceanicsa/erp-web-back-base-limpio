from datetime import date

import pytest

from ewoa.nomina.errors.errores_nomina import NominaDuplicateError, NominaInUseError
from ewoa.nomina.models import EstadoContratoChoices
from ewoa.nomina.services.contrato_empleado_service import ContratoEmpleadoService
from ewoa.nomina.services.retiro_motivo_service import RetiroMotivoService
from ewoa.nomina.tests.conftest import build_contrato_payload, crear_empleado
from ewoa.nomina.tests.factories import RetiroMotivoFactory


@pytest.mark.django_db
class TestRetiroMotivoService:
    def test_crear_motivo_propio(self, nomina_user):
        motivo = RetiroMotivoService.crear(
            nomina_user,
            {"descripcion": "Motivo tenant QA"},
        )

        assert motivo.pk is not None
        assert motivo.descripcion == "Motivo tenant QA"

    def test_descripcion_duplicada_rechazada(self, nomina_user):
        RetiroMotivoService.crear(nomina_user, {"descripcion": "Duplicado test"})

        with pytest.raises(NominaDuplicateError):
            RetiroMotivoService.crear(nomina_user, {"descripcion": "Duplicado test"})

    def test_eliminar_motivo_en_uso(self, nomina_user, contrato_catalogos):
        motivo = RetiroMotivoFactory(descripcion="Motivo en uso QA")
        empleado = crear_empleado(nomina_user, "300100200")
        payload = build_contrato_payload(empleado, contrato_catalogos)
        payload["retiro_motivo"] = motivo
        payload["estado_contrato"] = EstadoContratoChoices.RETIRADO
        payload["fecha_retiro"] = date(2026, 5, 1)
        ContratoEmpleadoService.crear(nomina_user, payload)

        with pytest.raises(NominaInUseError):
            RetiroMotivoService.eliminar(nomina_user, motivo.pk)

    def test_eliminar_motivo_sin_uso(self, nomina_user):
        motivo = RetiroMotivoService.crear(
            nomina_user,
            {"descripcion": "Motivo libre"},
        )

        RetiroMotivoService.eliminar(nomina_user, motivo.pk)
        assert not motivo.__class__.objects.filter(pk=motivo.pk).exists()
