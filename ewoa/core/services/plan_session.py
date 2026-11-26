"""
Sincroniza datos de plan de la empresa en la sesión Django (middleware de renovación).
"""

from __future__ import annotations

from typing import Any, Mapping


def sync_user_plan_session(request, empresa_payload: Mapping[str, Any] | None) -> None:
    """
    Actualiza claves de sesión usadas por RenovacionActivaMiddleware.
    """
    if not empresa_payload:
        return
    user = getattr(request, "user", None)
    if user and getattr(user, "empresa_id", None):
        request.session["plan_empresa_id"] = user.empresa_id
    request.session["plan_suscripcion"] = empresa_payload.get("plan_suscripcion")
    request.session["requiere_modal_seleccion_plan"] = bool(
        empresa_payload.get("requiere_modal_seleccion_plan")
    )
    request.session["certificado_digital"] = empresa_payload.get("certificado_digital")
