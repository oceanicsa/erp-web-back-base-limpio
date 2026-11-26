"""Pruebas del servicio de arrastre de saldos CxP al abrir períodos."""

from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import Tercero
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.cxp.models.documento_saldo import SaldoAnticipoTerceroCxp, SaldoCxp
from ewoa.cxp.services.saldo_cxp_periodo_service import SaldoCxpPeriodoService
from ewoa.inventory.models.documentos import Documento

User = get_user_model()

pytestmark = pytest.mark.django_db


class TestSaldoCxpPeriodoServiceLogica:
    def test_origen_operativo_enero(self):
        assert SaldoCxpPeriodoService._origen_operativo(2025, 1) == (2024, 12)

    def test_procesar_apertura_mes_13_no_copia(self):
        assert SaldoCxpPeriodoService.procesar_apertura(2024, 13) == 0


class TestSaldoCxpPeriodoServiceIntegracion:
    def test_copiar_entre_periodos(self):
        documento = Documento.objects.order_by("id").first()
        if documento is None:
            pytest.skip("Requiere al menos un documento en la BD de prueba")

        SaldoCxp.objects.create(
            anio=2024, mes=4, documento=documento, saldo=Decimal("90")
        )

        copiados = SaldoCxpPeriodoService.copiar_entre_periodos(2024, 4, 2024, 5)
        assert copiados == 1
        saldo = SaldoCxp.objects.get(anio=2024, mes=5, documento=documento)
        assert saldo.saldo == Decimal("90")

    def test_no_copia_saldo_documento_en_cero(self):
        documento = Documento.objects.order_by("id").first()
        if documento is None:
            pytest.skip("Requiere al menos un documento en la BD de prueba")

        SaldoCxp.objects.create(
            anio=2024, mes=3, documento=documento, saldo=Decimal("0")
        )

        copiados = SaldoCxpPeriodoService.copiar_entre_periodos(2024, 3, 2024, 4)
        assert copiados == 0
        assert not SaldoCxp.objects.filter(
            anio=2024, mes=4, documento=documento
        ).exists()

    def test_copiar_anticipos_entre_periodos(self):
        tercero = Tercero.objects.order_by("id").first()
        if tercero is None:
            pytest.skip("Requiere al menos un tercero en la BD de prueba")

        SaldoAnticipoTerceroCxp.objects.create(
            anio=2024, mes=9, tercero=tercero, saldo=Decimal("40")
        )

        copiados = SaldoCxpPeriodoService.copiar_anticipos_entre_periodos(
            2024, 9, 2024, 10
        )
        assert copiados == 1
        saldo = SaldoAnticipoTerceroCxp.objects.get(anio=2024, mes=10, tercero=tercero)
        assert saldo.saldo == Decimal("40")


class TestAbrirPeriodoInvocaCopiaCxp:
    def test_abrir_periodo_llama_procesar_apertura_cxp(self):
        user = User.objects.create_user(
            username="periodo_cxp_hook",
            email="periodo_cxp_hook@test.com",
            password="testpass",
        )
        user.is_superuser = True
        user.save()
        PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)

        with (
            patch.object(
                PeriodoService,
                "_copiar_saldos_periodo_anterior",
                return_value=0,
            ),
            patch(
                "ewoa.common.services.periodo_services.SaldoContablePeriodoService.procesar_apertura",
                return_value=0,
            ),
            patch(
                "ewoa.common.services.periodo_services.SaldoCxcPeriodoService.procesar_apertura",
                return_value=0,
            ),
            patch(
                "ewoa.common.services.periodo_services.SaldoCxpPeriodoService.procesar_apertura",
                return_value=3,
            ) as mock_cxp,
        ):
            PeriodoService.abrir_periodo(user, {})

        mock_cxp.assert_called_once_with(2024, 2)
