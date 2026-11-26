"""
Sugerencia de forma de pago para recibos POS (ingreso / egreso).
"""

from __future__ import annotations

from typing import Any, Optional

from django.contrib.auth.models import AbstractUser

from ewoa.common.models.tercero import Tercero
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.pos.errors.errores_forma_pago_sugerida import (
    PosFormaPagoSugeridaNotFoundError,
    PosFormaPagoSugeridaPermissionError,
    PosFormaPagoSugeridaRequiredFieldError,
    PosFormaPagoSugeridaTipoReciboInvalidoError,
)
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboEgreso, PosReciboIngreso
from ewoa.pos.services.validaciones_comunes import (
    get_forma_pago_activa,
    get_tercero_activo,
)


def _forma_activa_si_existe(forma_id: Optional[int]):
    if not forma_id:
        return None
    try:
        return get_forma_pago_activa(int(forma_id))
    except (FormaPagoNotFoundError, FormaPagoInactiveError):
        return None


def _payload_sugerencia(forma: FormaDePago) -> dict[str, Any]:
    return {
        "id": forma.id,
        "forma_de_pago": forma.id,
        "forma_de_pago_desc": (forma.descripcion or "").strip(),
    }


def _normalizar_tipo_recibo(raw: Any) -> str:
    if raw is None or (isinstance(raw, str) and not str(raw).strip()):
        raise PosFormaPagoSugeridaRequiredFieldError(campo="tipo_recibo")
    s = str(raw).strip().lower()
    if s in ("ingreso", "egreso"):
        return s
    raise PosFormaPagoSugeridaTipoReciboInvalidoError()


class FormaPagoReciboSugeridaService:
    """GET api/pos/forma-pago-recibo-ingreso/?tercero=&tipo_recibo=ingreso|egreso"""

    @staticmethod
    def _check_permission(user: AbstractUser, tipo_recibo: str) -> None:
        if not user.is_authenticated:
            raise PosFormaPagoSugeridaPermissionError()
        perm = (
            "pos.view_posreciboingreso"
            if tipo_recibo == "ingreso"
            else "pos.view_posreciboegreso"
        )
        if not user.has_perm(perm):
            raise PosFormaPagoSugeridaPermissionError()

    @staticmethod
    def sugerir(user: AbstractUser, tercero_id: int, tipo_recibo_raw: Any) -> dict:
        tipo = _normalizar_tipo_recibo(tipo_recibo_raw)
        FormaPagoReciboSugeridaService._check_permission(user, tipo)

        if tercero_id is None:
            raise PosFormaPagoSugeridaRequiredFieldError(campo="tercero")
        try:
            tid = int(tercero_id)
        except (TypeError, ValueError):
            raise PosFormaPagoSugeridaRequiredFieldError(campo="tercero") from None
        if tid < 1:
            raise PosFormaPagoSugeridaRequiredFieldError(campo="tercero")

        tercero = get_tercero_activo(tid)
        tercero = Tercero.objects.select_related(
            "forma_de_pago_predeterminada", "forma_de_pago_proveedor"
        ).get(pk=tercero.pk)

        if tipo == "ingreso":
            fp = _forma_activa_si_existe(tercero.forma_de_pago_predeterminada_id)
            if fp:
                return {
                    "message": "Se encontró una forma de pago sugerida",
                    "data": _payload_sugerencia(fp),
                }
            ultimo = (
                PosReciboIngreso.objects.filter(
                    tercero_id=tid, forma_de_pago_id__isnull=False
                )
                .select_related("forma_de_pago")
                .order_by("-created_at", "-fecha", "-numero")
                .first()
            )
        else:
            fp = _forma_activa_si_existe(tercero.forma_de_pago_proveedor_id)
            if fp:
                return {
                    "message": "Se encontró una forma de pago sugerida",
                    "data": _payload_sugerencia(fp),
                }
            ultimo = (
                PosReciboEgreso.objects.filter(
                    tercero_id=tid, forma_de_pago_id__isnull=False
                )
                .select_related("forma_de_pago")
                .order_by("-created_at", "-fecha", "-numero")
                .first()
            )

        if ultimo and ultimo.forma_de_pago_id:
            fp = _forma_activa_si_existe(ultimo.forma_de_pago_id)
            if fp:
                return {
                    "message": "Se encontró una forma de pago sugerida",
                    "data": _payload_sugerencia(fp),
                }

        raise PosFormaPagoSugeridaNotFoundError()
