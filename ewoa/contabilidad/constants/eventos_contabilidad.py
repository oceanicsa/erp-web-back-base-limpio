"""
Constantes de eventos del puente a contabilización (HU-CTB-002).
"""

from __future__ import annotations

from django.conf import settings

from ewoa.core.queue.client import default_stream_name

EVENT_CONTABILIZAR_DOCUMENTO = "contabilizar.documento"
EVENT_REVERTIR_CONTABILIDAD = "revertir.contabilidad"

ORIGEN_INVENTORY = "inventory"
ORIGEN_CXC = "cxc"
ORIGEN_CXP = "cxp"
ORIGEN_POS = "pos"
ORIGEN_NOMINA = "nomina"


MOMENTO_CERRAR = "cerrar"
MOMENTO_PAGAR = "pagar"
MOMENTO_MANUAL = "manual"

TIPO_RECIBO_POS_INGRESO = "ingreso"
TIPO_RECIBO_POS_EGRESO = "egreso"


def stream_contabilidad() -> str:
    """
    Nombre del stream Redis para eventos de contabilización.
    """
    custom = getattr(settings, "REDIS_EVENTS_STREAM_CONTABILIDAD", None)
    if custom:
        return str(custom).strip()
    return f"{default_stream_name()}:contabilidad"


def usuario_disparador_id_desde_user(user) -> int | None:
    """
    Usuario de la sesión HTTP que disparó el encolado (pagar, cerrar, recibo).
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    uid = getattr(user, "id", None)
    if uid is None:
        return None
    try:
        return int(uid)
    except (TypeError, ValueError):
        return None


def payload_usuario_disparador(user) -> dict[str, int]:
    """
    Fragmento de payload con el usuario de sesión, si aplica.
    """
    uid = usuario_disparador_id_desde_user(user)
    if uid is None:
        return {}
    return {"usuario_disparador_id": uid}
