"""Pruebas del servicio de arrastre de saldos CxC al abrir períodos."""

from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import Tercero
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.cxc.models.documento_saldo import SaldoAnticipoTercero, SaldoCxc
from ewoa.cxc.services.saldo_cxc_periodo_service import SaldoCxcPeriodoService
from ewoa.inventory.models.documentos import Documento

User = get_user_model()

pytestmark = pytest.mark.django_db


class TestSaldoCxcPeriodoServiceLogica:
    def test_origen_operativo_enero(self):
        assert SaldoCxcPeriodoService._origen_operativo(2025, 1) == (2024, 12)

    def test_origen_operativo_mes_intermedio(self):
        assert SaldoCxcPeriodoService._origen_operativo(2024, 6) == (2024, 5)

    def test_procesar_apertura_mes_13_no_copia(self):
        assert SaldoCxcPeriodoService.procesar_apertura(2024, 13) == 0

    def test_procesar_apertura_sin_periodo_origen(self):
        assert SaldoCxcPeriodoService.procesar_apertura(2024, 4) == 0


class TestSaldoCxcPeriodoServiceIntegracion:
    def test_copiar_entre_periodos(self):
        documento = Documento.objects.order_by("id").first()
        if documento is None:
            pytest.skip("Requiere al menos un documento en la BD de prueba")

        SaldoCxc.objects.create(
            anio=2024, mes=2, documento=documento, saldo=Decimal("75.25")
        )

        copiados = SaldoCxcPeriodoService.copiar_entre_periodos(2024, 2, 2024, 3)
        assert copiados == 1
        saldo = SaldoCxc.objects.get(anio=2024, mes=3, documento=documento)
        assert saldo.saldo == Decimal("75.25")

    def test_procesar_apertura_mes_intermedio(self):
        documento = Documento.objects.order_by("id").first()
        if documento is None:
            pytest.skip("Requiere al menos un documento en la BD de prueba")

        PeriodoFactory(anio=2024, mes=8, estado=EstadoPeriodoChoices.ABIERTO)
        SaldoCxc.objects.create(
            anio=2024, mes=8, documento=documento, saldo=Decimal("120")
        )

        copiados = SaldoCxcPeriodoService.procesar_apertura(2024, 9)
        assert copiados == 1
        assert SaldoCxc.objects.filter(
            anio=2024, mes=9, documento=documento, saldo=Decimal("120")
        ).exists()

    def test_no_copia_saldo_documento_en_cero(self):
        documento = Documento.objects.order_by("id").first()
        if documento is None:
            pytest.skip("Requiere al menos un documento en la BD de prueba")

        SaldoCxc.objects.create(
            anio=2024, mes=3, documento=documento, saldo=Decimal("0")
        )

        copiados = SaldoCxcPeriodoService.copiar_entre_periodos(2024, 3, 2024, 4)
        assert copiados == 0
        assert not SaldoCxc.objects.filter(
            anio=2024, mes=4, documento=documento
        ).exists()

    def test_copiar_anticipos_entre_periodos(self):
        tercero = Tercero.objects.order_by("id").first()
        if tercero is None:
            pytest.skip("Requiere al menos un tercero en la BD de prueba")

        SaldoAnticipoTercero.objects.create(
            anio=2024, mes=6, tercero=tercero, saldo=Decimal("55.50")
        )

        copiados = SaldoCxcPeriodoService.copiar_anticipos_entre_periodos(
            2024, 6, 2024, 7
        )
        assert copiados == 1
        saldo = SaldoAnticipoTercero.objects.get(anio=2024, mes=7, tercero=tercero)
        assert saldo.saldo == Decimal("55.50")


class TestAbrirPeriodoInvocaCopiaCxc:
    def test_abrir_periodo_llama_procesar_apertura_cxc(self):
        user = User.objects.create_user(
            username="periodo_cxc_hook",
            email="periodo_cxc_hook@test.com",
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
                "ewoa.common.services.periodo_services.SaldoCxcPeriodoService.procesar_apertura",
                return_value=2,
            ) as mock_cxc,
            patch(
                "ewoa.common.services.periodo_services.SaldoContablePeriodoService.procesar_apertura",
                return_value=0,
            ),
            patch(
                "ewoa.common.services.periodo_services.SaldoCxpPeriodoService.procesar_apertura",
                return_value=0,
            ),
        ):
            PeriodoService.abrir_periodo(user, {})

        mock_cxc.assert_called_once_with(2024, 2)
