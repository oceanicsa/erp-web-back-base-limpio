"""
Servicio que centraliza la validación de plan activo, expiración, módulos, límites y trial.
Usa el plan cargado en login (sesión). Si no está en sesión, hace fallback a consulta al admin.

REGLA: Nunca usar plan.es_plan_prueba ni plan.titulo en vistas. Toda restricción pasa por PlanValidator.
"""

from datetime import date
from typing import Any, Optional

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ewoa.core.services.plan_admin_service import (
    DEFAULT_CANTIDAD_BODEGAS_PLAN,
    ESTADO_RENOVACION_ACTIVO,
    get_plan_suscripcion_from_admin,
)

# Claves de sesión donde se guarda el plan cargado en login
SESSION_KEY_PLAN_EMPRESA_ID = "plan_empresa_id"
SESSION_KEY_PLAN_SUSCRIPCION = "plan_suscripcion"

# Códigos de módulo (deben coincidir con ModuloPlanChoices del admin)
MODULO_FACTURACION = 1
MODULO_NOMINA = 6

# Features que requieren estar explícitas en plan.features (add-ons de pago).
EXPLICIT_PLAN_FEATURES = frozenset(
    {
        "impresion_directa",
    }
)

TRIAL_BLOCKED_FEATURES = frozenset(
    {
        "facturacion",
        "impresion_directa",
    }
)

# Campos que cambian tras compras Wompi
# aunque el resto del plan siga en sesión del login.
PLAN_ADDON_LIMIT_KEYS = (
    "cantidad_usuarios",
    "cantidad_bodegas",
    "cantidad_usuarios_adicionales",
    "cantidad_usuarios_total",
    "usuarios_adicionales_fecha_renovacion",
    "usuarios_adicionales_precio_unitario",
    "cantidad_bodegas_adicionales",
    "cantidad_bodegas_total",
    "bodegas_adicionales_fecha_renovacion",
    "bodegas_adicionales_precio_unitario",
)


def _merge_plan_addon_limits_from_admin(plan: dict, empresa_id: int) -> dict:
    """
    Actualiza cupos de add-ons (usuarios/bodegas) desde la BD admin.

    ``bodegas-plan-uso`` consulta admin en cada GET; ``PlanValidator`` usaba solo
    la copia en sesión y quedaba desfasado tras pagos sin re-login.
    """
    data = get_plan_suscripcion_from_admin(empresa_id)
    fresh = (data or {}).get("plan_suscripcion") or {}
    if not fresh:
        return plan
    merged = dict(plan)
    for key in PLAN_ADDON_LIMIT_KEYS:
        if key in fresh:
            merged[key] = fresh[key]
    return merged


def _get_plan_from_session(request) -> Optional[dict]:
    """Obtiene el plan guardado en sesión si corresponde a la empresa del usuario."""
    if not request.user or not request.user.is_authenticated:
        return None
    empresa_id = getattr(request.user, "empresa_id", None)
    if empresa_id is None:
        return None
    if request.session.get(SESSION_KEY_PLAN_EMPRESA_ID) != empresa_id:
        return None
    return request.session.get(SESSION_KEY_PLAN_SUSCRIPCION)


def _parse_fecha_expiracion(fecha_expiracion: Any) -> Optional[date]:
    """Convierte fecha_expiracion (str o date) a date para comparar."""
    if not fecha_expiracion:
        return None
    if hasattr(fecha_expiracion, "year") and hasattr(fecha_expiracion, "month"):
        return fecha_expiracion
    try:
        return date.fromisoformat(str(fecha_expiracion)[:10])
    except (ValueError, TypeError):
        return None


class PlanValidator:
    """
    Valida que la empresa tenga un plan activo no expirado. Usa el plan cargado
    en login (sesión); si no está en sesión o no coincide la empresa, consulta al admin
    y actualiza la sesión.
    """

    def __init__(self, request):
        self.request = request
        empresa_id = getattr(request.user, "empresa_id", None) if request.user else None
        if empresa_id is None:
            raise ValidationError(
                {
                    "detail": "El usuario no tiene una empresa asignada. (No se puede validar el plan sin empresa)"
                }
            )
        self.empresa_id = empresa_id
        plan = _get_plan_from_session(request)
        if not plan:
            data = get_plan_suscripcion_from_admin(empresa_id)
            if not data or not data.get("plan_suscripcion"):
                raise ValidationError({"detail": "La empresa no tiene un plan activo."})
            plan = data["plan_suscripcion"]
        else:
            plan = _merge_plan_addon_limits_from_admin(plan, empresa_id)
        request.session[SESSION_KEY_PLAN_EMPRESA_ID] = empresa_id
        request.session[SESSION_KEY_PLAN_SUSCRIPCION] = plan
        self._plan = plan
        estado = self._plan.get("estado")
        if estado is not None and estado != ESTADO_RENOVACION_ACTIVO:
            raise ValidationError({"detail": "El plan no está activo."})

    def is_trial(self) -> bool:
        """Indica si el plan activo es plan de prueba."""
        return bool(self._plan.get("is_trial") or self._plan.get("es_plan_prueba"))

    def has_feature(self, feature_code: str) -> bool:
        """
        Trial bloquea features en TRIAL_BLOCKED_FEATURES.
        Add-ons de pago deben aparecer en plan.features o en configuración tenant.
        """
        if feature_code == "impresion_directa":
            from ewoa.core.services.impresion_directa_admin_service import (
                empresa_tiene_impresion_directa_admin,
            )

            return empresa_tiene_impresion_directa_admin(self.empresa_id)

        if self.is_trial() and feature_code in TRIAL_BLOCKED_FEATURES:
            return False
        if feature_code in EXPLICIT_PLAN_FEATURES:
            features = self._plan.get("features") or []
            if isinstance(features, list) and feature_code in features:
                return True
            return False
        return True

    def has_module(self, modulo: int) -> bool:
        """Indica si el plan activo incluye el módulo dado (código entero)."""
        modulos = self._plan.get("modulos") or []
        return any(m.get("modulo") == modulo for m in modulos)

    def can_create_user(self, total_users: int) -> bool:
        """Indica si se puede crear otro usuario según límite plan + adicionales (0 = ilimitado)."""
        base = self._plan.get("cantidad_usuarios") or 0
        if base == 0:
            return True
        adicionales = self._plan.get("cantidad_usuarios_adicionales") or 0
        limite = base + adicionales
        return total_users < limite

    def can_create_bodega(self, total_bodegas: int) -> bool:
        """Indica si se puede crear otra bodega según cupo plan (por empresa) + adicionales."""
        total_limite = self._plan.get("cantidad_bodegas_total")
        if total_limite is not None:
            try:
                limite = int(total_limite)
            except (TypeError, ValueError):
                limite = self._bodegas_plan_base()
        else:
            adicionales = self._plan.get("cantidad_bodegas_adicionales") or 0
            limite = self._bodegas_plan_base() + int(adicionales or 0)
        return total_bodegas < limite

    def _bodegas_plan_base(self) -> int:
        """Bodegas incluidas en el plan activo de la empresa (no add-ons)."""
        base = self._plan.get("cantidad_bodegas")
        if base is not None:
            try:
                return max(int(base), 1)
            except (TypeError, ValueError):
                pass
        return DEFAULT_CANTIDAD_BODEGAS_PLAN

    def can_create_invoice(self, total_folios: int) -> bool:
        """
        Indica si se puede crear factura: no bloqueado por trial, tiene módulo Facturación
        y no supera folios (0 = ilimitado).
        """
        if not self.has_feature("facturacion"):
            return False
        if not self.has_module(MODULO_FACTURACION):
            return False
        limite = self._plan.get("cantidad_folios_iniciales") or 0
        if limite == 0:
            return True
        return total_folios < limite


def ensure_document_payment_allowed(user) -> None:
    """
    Bloquea pagar documentos (FV, FC, POS, etc.) si el plan está inactivo o en mora.
    Consulta admin en cada pago (no solo la copia en sesión).
    """
    from django.utils.translation import gettext as _

    from ewoa.core.exceptions import PlanValidationError
    from ewoa.core.permissions.plan_permissions import _plan_error_from_validation

    empresa_id = getattr(user, "empresa_id", None)
    if empresa_id is None:
        raise PlanValidationError(
            _plan_error_from_validation(
                ValidationError(
                    {
                        "detail": _(
                            "El usuario no tiene una empresa asignada."
                        )
                    }
                )
            )
        )
    data = get_plan_suscripcion_from_admin(empresa_id)
    if not data or not data.get("plan_suscripcion"):
        raise PlanValidationError(
            _plan_error_from_validation(
                ValidationError(
                    {"detail": _("La empresa no tiene un plan activo.")}
                )
            )
        )
    estado = data.get("estado_renovacion")
    if estado != ESTADO_RENOVACION_ACTIVO:
        raise PlanValidationError(
            _plan_error_from_validation(
                ValidationError({"detail": _("El plan no está activo.")})
            )
        )
    plan = data["plan_suscripcion"]
    fecha = _parse_fecha_expiracion(plan.get("fecha_expiracion"))
    hoy = timezone.localdate()
    if fecha and fecha < hoy:
        raise PlanValidationError(
            _plan_error_from_validation(
                ValidationError(
                    {
                        "detail": _(
                            "La suscripción está en mora. "
                            "Renueve el plan para pagar documentos."
                        )
                    }
                )
            )
        )


def count_users_for_plan_limit(empresa_id: int) -> int:
    """
    Cuenta usuarios que consumen cupo del plan: activos y no eliminados (soft delete).
    Excluye cuentas de servicio global (soporte multi-empresa).
    """
    from django.contrib.auth import get_user_model

    from ewoa.users.services.global_empresa_access_service import (
        q_excluir_cuentas_servicio_global,
    )

    User = get_user_model()
    return (
        User.all_objects.using("default")
        .filter(empresa_id=empresa_id, is_deleted=False, is_active=True)
        .exclude(q_excluir_cuentas_servicio_global())
        .count()
    )


def count_bodegas_for_plan_limit() -> int:
    """Cuenta bodegas activas que consumen cupo del plan."""
    from ewoa.inventory.models.bodega import Bodega

    return Bodega.objects.filter(activo=True).count()
