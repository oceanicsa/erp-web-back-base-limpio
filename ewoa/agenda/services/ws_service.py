from __future__ import annotations

from typing import Any, Dict

from django.utils.translation import gettext as _


def enviar_agenda_event_empresa(empresa_id: int, payload: Dict[str, Any]) -> None:
    from ewoa.core.services.notification_service import enviar_notificacion_empresa

    evento = payload.get("evento", "agenda_actualizada")
    enviar_notificacion_empresa(
        empresa_id,
        titulo=_("Agenda"),
        mensaje=str(payload.get("mensaje") or evento),
        nivel="info",
        evento=evento,
        **{k: v for k, v in payload.items() if k not in ("evento", "mensaje")},
    )


def enviar_slot_conflicto_usuario(user_id: int, payload: Dict[str, Any]) -> None:
    from ewoa.core.services.notification_service import enviar_notificacion_usuario

    enviar_notificacion_usuario(
        user_id,
        titulo=_("Horario ocupado"),
        mensaje=str(
            payload.get("mensaje")
            or _("Ese horario acaba de ser reservado. Elige otro.")
        ),
        nivel="warning",
        evento="slot_ocupado_conflicto",
        **payload,
    )
