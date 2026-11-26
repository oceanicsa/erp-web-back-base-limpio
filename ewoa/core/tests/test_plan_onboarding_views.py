"""
Tests onboarding selección de plan (tenant API + serializer).
"""

import pytest

from ewoa.core.services.plan_admin_service import (
    _calcular_requiere_modal_seleccion_plan,
)

pytestmark = pytest.mark.django_db


def test_calcular_requiere_modal_false_sin_plan():
    assert (
        _calcular_requiere_modal_seleccion_plan(
            plan_onboarding_resuelto=False,
            plan_data=None,
            estado_renovacion=None,
        )
        is False
    )


def test_calcular_requiere_modal_true_plan_prueba_activo_primera_vez():
    assert (
        _calcular_requiere_modal_seleccion_plan(
            plan_onboarding_resuelto=False,
            plan_data={"id": 1, "es_plan_prueba": True, "is_trial": True},
            estado_renovacion=1,
        )
        is True
    )


def test_calcular_requiere_modal_false_con_plan_pago_activo():
    assert (
        _calcular_requiere_modal_seleccion_plan(
            plan_onboarding_resuelto=False,
            plan_data={"id": 1, "es_plan_prueba": False},
            estado_renovacion=1,
        )
        is False
    )


def test_calcular_requiere_modal_false_si_resuelto():
    assert (
        _calcular_requiere_modal_seleccion_plan(
            plan_onboarding_resuelto=True,
            plan_data={"id": 1, "es_plan_prueba": True},
            estado_renovacion=1,
        )
        is False
    )
