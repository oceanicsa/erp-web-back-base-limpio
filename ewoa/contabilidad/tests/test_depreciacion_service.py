"""Pruebas — cálculo y guardado de depreciaciones."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_depreciacion import DepreciacionMesCierreError
from ewoa.contabilidad.models.activo_fijo_depreciacion import ActivoFijoDepreciacion
from ewoa.contabilidad.models.depreciacion_periodo import DepreciacionPeriodo
from ewoa.contabilidad.services.depreciacion_calculo_service import (
    ParamsCuotaDepreciacion,
    calcular_cuota_mes,
    cuota_linea_recta,
    cuota_saldos_decrecientes,
    tasa_saldos_decrecientes_mensual,
)
from ewoa.contabilidad.services.depreciacion_constants import (
    EstadoActivoFijoDepreciacionChoices,
    MetodoDepreciacionChoices,
)
from ewoa.contabilidad.services.depreciacion_service import DepreciacionPeriodoService
from ewoa.contabilidad.tests.factories import ActivoFijoDepreciacionFactory

User = get_user_model()


def _user_depreciacion():
    user = User.objects.create_user(
        username="dep_test", email="dep_test@test.com", password="test"
    )
    user.is_superuser = True
    user.save()
    return user


class TestDepreciacionCalculo:
    def test_linea_recta_cuota_constante(self):
        cuota = cuota_linea_recta(
            valor_inicial=Decimal("1200000"),
            valor_residual=Decimal("0"),
            vida_util_meses=120,
            valor_libros=Decimal("1200000"),
            meses_depreciados=0,
        )
        assert cuota == Decimal("10000.000000")

    def test_linea_recta_ultima_cuota_ajusta_residual(self):
        cuota = cuota_linea_recta(
            valor_inicial=Decimal("1000"),
            valor_residual=Decimal("100"),
            vida_util_meses=10,
            valor_libros=Decimal("150"),
            meses_depreciados=9,
        )
        assert cuota == Decimal("50.000000")

    def test_saldos_decrecientes_tasa_con_residual(self):
        tasa = tasa_saldos_decrecientes_mensual(
            valor_inicial=Decimal("1000"),
            valor_residual=Decimal("100"),
            vida_util_meses=10,
        )
        assert tasa == Decimal("0.205672")

    def test_saldos_decrecientes_vr_cero_usa_tasa_uniforme(self):
        cuota = cuota_saldos_decrecientes(
            valor_inicial=Decimal("1200000"),
            valor_residual=Decimal("0"),
            vida_util_meses=120,
            valor_libros=Decimal("1200000"),
        )
        assert cuota == Decimal("10000.000000")

    def test_saldos_decrecientes_no_baja_de_residual(self):
        cuota = cuota_saldos_decrecientes(
            valor_inicial=Decimal("10000"),
            valor_residual=Decimal("1000"),
            vida_util_meses=10,
            valor_libros=Decimal("1050"),
        )
        assert cuota == Decimal("50.000000")
        assert Decimal("1050") - cuota >= Decimal("1000")

    def test_calcular_cuota_mes_linea_recta(self):
        cuota = calcular_cuota_mes(
            ParamsCuotaDepreciacion(
                metodo=MetodoDepreciacionChoices.LINEA_RECTA,
                valor_inicial=Decimal("600000"),
                valor_residual=Decimal("0"),
                vida_util_meses=60,
                valor_libros=Decimal("600000"),
                meses_depreciados=0,
            )
        )
        assert cuota == Decimal("10000.000000")


@pytest.mark.django_db
class TestDepreciacionPeriodoService:
    def test_rechaza_mes_13(self):
        user = _user_depreciacion()
        with pytest.raises(DepreciacionMesCierreError):
            DepreciacionPeriodoService.calcular_preview(user, anio=2025, mes=13)

    def test_guardar_periodo_actualiza_activo(self):
        user = _user_depreciacion()
        PeriodoFactory(anio=2025, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        activo = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("120000"),
            valor_residual=Decimal("0"),
            vida_util_meses=12,
            valor_libros=Decimal("120000"),
            metodo_depreciacion=MetodoDepreciacionChoices.LINEA_RECTA,
        )

        resultado = DepreciacionPeriodoService.guardar_periodo(
            user, anio=2025, mes=3, activo_ids=[activo.id]
        )
        assert resultado["cantidad"] == 1

        activo.refresh_from_db()
        assert activo.meses_depreciados == 1
        assert activo.valor_libros == Decimal("110000.000000")
        assert DepreciacionPeriodo.objects.filter(
            activo_fijo=activo, anio=2025, mes=3
        ).exists()

    def test_finaliza_activo_al_llegar_a_vida_util(self):
        user = _user_depreciacion()
        PeriodoFactory(anio=2025, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
        activo = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("12000"),
            valor_residual=Decimal("0"),
            vida_util_meses=1,
            valor_libros=Decimal("12000"),
            meses_depreciados=0,
        )

        DepreciacionPeriodoService.guardar_periodo(
            user, anio=2025, mes=1, activo_ids=[activo.id]
        )
        activo.refresh_from_db()
        assert activo.estado == EstadoActivoFijoDepreciacionChoices.FINALIZADO

    def test_guardar_periodo_multiples_activos(self):
        user = _user_depreciacion()
        PeriodoFactory(anio=2025, mes=3, estado=EstadoPeriodoChoices.ABIERTO)
        activo_lineal = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("120000"),
            valor_residual=Decimal("0"),
            vida_util_meses=12,
            valor_libros=Decimal("120000"),
            metodo_depreciacion=MetodoDepreciacionChoices.LINEA_RECTA,
        )
        activo_decreciente = ActivoFijoDepreciacionFactory(
            valor_inicial=Decimal("240000"),
            valor_residual=Decimal("24000"),
            vida_util_meses=24,
            valor_libros=Decimal("240000"),
            metodo_depreciacion=MetodoDepreciacionChoices.SALDOS_DECRECIENTES,
        )

        resultado = DepreciacionPeriodoService.guardar_periodo(
            user,
            anio=2025,
            mes=3,
            activo_ids=[activo_lineal.id, activo_decreciente.id],
        )

        assert resultado["cantidad"] == 2
        assert len(resultado["periodos_guardados"]) == 2
        assert DepreciacionPeriodo.objects.filter(
            anio=2025, mes=3, activo_fijo_id=activo_lineal.id
        ).exists()
        assert DepreciacionPeriodo.objects.filter(
            anio=2025, mes=3, activo_fijo_id=activo_decreciente.id
        ).exists()
