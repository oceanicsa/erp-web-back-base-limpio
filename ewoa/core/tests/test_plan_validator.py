"""
Pruebas para PlanValidator y permisos de plan.
El plan se toma de sesión (cargado en login). Sin plan en sesión se exige error.

Ejecutar con Docker (testing.yml):
  docker compose -f testing.yml -p erp-web-back-dev run --rm django \\
    python -m pytest ewoa/core/tests/test_plan_validator.py -v --nomigrations --create-db

Si hay conflicto de migraciones, usar --nomigrations --create-db (como en CI).
"""

from datetime import date, timedelta

import pytest
from django.test import RequestFactory
from rest_framework.exceptions import ValidationError

from ewoa.core.permissions.plan_permissions import (
    NotTrialPermission,
    PlanActivoPermission,
)
from ewoa.core.services.plan_validator import (
    MODULO_FACTURACION,
    SESSION_KEY_PLAN_EMPRESA_ID,
    SESSION_KEY_PLAN_SUSCRIPCION,
    PlanValidator,
    _parse_fecha_expiracion,
)


def _plan_dict(
    is_trial=False,
    modulos=None,
    cantidad_usuarios=10,
    cantidad_folios_iniciales=100,
    fecha_expiracion=None,
):
    """Dict mínimo de plan como el que viene del admin/sesión."""
    if modulos is None:
        modulos = [{"modulo": MODULO_FACTURACION}]
    if fecha_expiracion is None:
        fecha_expiracion = (date.today() + timedelta(days=30)).isoformat()
    return {
        "id": 1,
        "titulo": "Plan Prueba" if is_trial else "Plan Pro",
        "es_plan_prueba": is_trial,
        "is_trial": is_trial,
        "modulos": modulos,
        "cantidad_usuarios": cantidad_usuarios,
        "cantidad_folios_iniciales": cantidad_folios_iniciales,
        "fecha_expiracion": fecha_expiracion,
    }


def _request_with_plan(empresa_id=1, plan=None, user_empresa_id=1):
    """Request con user y sesión con plan."""
    rf = RequestFactory()
    request = rf.get("/")
    request.session = {}
    if plan is not None and user_empresa_id is not None:
        request.session[SESSION_KEY_PLAN_EMPRESA_ID] = user_empresa_id
        request.session[SESSION_KEY_PLAN_SUSCRIPCION] = plan
    user = type(
        "User",
        (),
        {"empresa_id": user_empresa_id, "is_authenticated": True},
    )()
    request.user = user
    return request


@pytest.mark.django_db
class TestParseFechaExpiracion:
    def test_parse_string_iso(self):
        assert _parse_fecha_expiracion("2025-12-31") == date(2025, 12, 31)
        assert _parse_fecha_expiracion("2025-12-31T00:00:00") == date(2025, 12, 31)

    def test_parse_date(self):
        d = date(2025, 6, 15)
        assert _parse_fecha_expiracion(d) == d

    def test_parse_none_or_empty(self):
        assert _parse_fecha_expiracion(None) is None
        assert _parse_fecha_expiracion("") is None


@pytest.mark.django_db
class TestPlanValidator:
    """PlanValidator con plan en sesión (no llama al admin)."""

    def test_sin_empresa_id_raise(self):
        request = _request_with_plan(user_empresa_id=None)
        request.user.empresa_id = None
        with pytest.raises(ValidationError) as exc_info:
            PlanValidator(request)
        assert "empresa" in str(exc_info.value.detail).lower()

    def test_sin_plan_en_sesion_raise(self):
        """Sin plan en sesión se exige error (no se consulta al admin)."""
        request = _request_with_plan(plan=None, user_empresa_id=1)
        request.session = {}
        with pytest.raises(ValidationError) as exc_info:
            PlanValidator(request)
        assert "no tiene un plan activo" in str(exc_info.value.detail).lower()

    def test_plan_en_sesion_valido(self):
        plan = _plan_dict(is_trial=False)
        request = _request_with_plan(empresa_id=1, plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.empresa_id == 1
        assert v.is_trial() is False
        assert v.has_feature("facturacion") is True
        assert v.has_module(MODULO_FACTURACION) is True
        assert v.can_create_user(5) is True
        assert v.can_create_user(10) is False
        assert v.can_create_invoice(50) is True
        assert v.can_create_invoice(100) is False

    def test_plan_trial_bloquea_facturacion(self):
        plan = _plan_dict(is_trial=True)
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.is_trial() is True
        assert v.has_feature("facturacion") is False
        assert v.can_create_invoice(0) is False

    def test_plan_trial_respeta_impresion_directa_admin(self, mocker):
        mocker.patch(
            "ewoa.core.services.impresion_directa_admin_service."
            "empresa_tiene_impresion_directa_admin",
            return_value=True,
        )
        plan = _plan_dict(is_trial=True)
        request = _request_with_plan(plan=plan, user_empresa_id=12)
        v = PlanValidator(request)
        assert v.has_feature("impresion_directa") is True

    def test_plan_sin_modulo_facturacion(self):
        plan = _plan_dict(modulos=[], is_trial=False)
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.has_module(MODULO_FACTURACION) is False
        assert v.can_create_invoice(0) is False

    def test_plan_expirado_no_bloquea_si_estado_es_activo(self):
        plan = _plan_dict(
            fecha_expiracion=(date.today() - timedelta(days=1)).isoformat()
        )
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        # La validación actual solo bloquea por estado del plan, no por fecha_expiracion.
        validator = PlanValidator(request)
        assert validator.empresa_id == 1

    def test_can_create_user_ilimitado(self):
        plan = _plan_dict(cantidad_usuarios=0)
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.can_create_user(1000) is True

    def test_can_create_user_con_adicionales(self):
        plan = _plan_dict(cantidad_usuarios=4)
        plan["cantidad_usuarios_adicionales"] = 2
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.can_create_user(5) is True
        assert v.can_create_user(6) is False

    def test_can_create_invoice_folios_ilimitados(self):
        plan = _plan_dict(cantidad_folios_iniciales=0, is_trial=False)
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.can_create_invoice(10000) is True

    def test_can_create_bodega_con_cupo_plan_base_y_adicional(self):
        plan = _plan_dict()
        plan["cantidad_bodegas"] = 3
        plan["cantidad_bodegas_adicionales"] = 1
        plan["cantidad_bodegas_total"] = 4
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.can_create_bodega(3) is True
        assert v.can_create_bodega(4) is False

    def test_can_create_bodega_con_cupo(self):
        plan = _plan_dict()
        plan["cantidad_bodegas_adicionales"] = 1
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.can_create_bodega(1) is True
        assert v.can_create_bodega(2) is False

    def test_can_create_bodega_solo_base(self):
        plan = _plan_dict()
        plan["cantidad_bodegas_adicionales"] = 0
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        v = PlanValidator(request)
        assert v.can_create_bodega(0) is True
        assert v.can_create_bodega(1) is False

    def test_plan_validator_refresca_addons_desde_admin(self, monkeypatch):
        stale_plan = _plan_dict()
        stale_plan["cantidad_bodegas"] = 1
        stale_plan["cantidad_bodegas_adicionales"] = 0
        stale_plan["cantidad_bodegas_total"] = 1
        request = _request_with_plan(plan=stale_plan, user_empresa_id=42)

        def fake_admin(empresa_id):
            assert empresa_id == 42
            fresh = _plan_dict()
            fresh["cantidad_bodegas"] = 1
            fresh["cantidad_bodegas_adicionales"] = 52
            fresh["cantidad_bodegas_total"] = 53
            return {"plan_suscripcion": fresh}

        monkeypatch.setattr(
            "ewoa.core.services.plan_validator.get_plan_suscripcion_from_admin",
            fake_admin,
        )
        v = PlanValidator(request)
        assert v.can_create_bodega(50) is True
        assert v.can_create_bodega(53) is False
        assert request.session["plan_suscripcion"]["cantidad_bodegas_total"] == 53


@pytest.mark.django_db
class TestPlanPermissions:
    """PlanActivoPermission y NotTrialPermission."""

    def test_plan_activo_sin_usuario(self):
        rf = RequestFactory()
        request = rf.get("/")
        request.user = None
        assert PlanActivoPermission().has_permission(request, None) is False

    def test_plan_activo_sin_empresa_id(self):
        rf = RequestFactory()
        request = rf.get("/")
        request.user = type(
            "User",
            (),
            {"is_authenticated": True, "empresa_id": None},
        )()
        assert PlanActivoPermission().has_permission(request, None) is False

    def test_plan_activo_con_plan_valido(self):
        plan = _plan_dict(is_trial=False)
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        request.user.is_authenticated = True
        assert PlanActivoPermission().has_permission(request, None) is True

    def test_not_trial_con_plan_trial(self):
        plan = _plan_dict(is_trial=True)
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        request.user.is_authenticated = True
        assert NotTrialPermission().has_permission(request, None) is False

    def test_not_trial_con_plan_no_trial(self):
        plan = _plan_dict(is_trial=False)
        request = _request_with_plan(plan=plan, user_empresa_id=1)
        request.user.is_authenticated = True
        assert NotTrialPermission().has_permission(request, None) is True
