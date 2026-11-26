"""Registro centralizado de eventos de campaña."""

from __future__ import annotations

from typing import Any, Optional

from ewoa.marketing.models.base import TipoEventoCampaniaChoices
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.evento import EventoCampaniaMarketing
from ewoa.marketing.models.regla import ReglaCampania


def registrar_evento(
    tipo: str,
    *,
    tercero_id: Optional[int] = None,
    regla: Optional[ReglaCampania] = None,
    envio: Optional[EnvioMarketing] = None,
    cupon: Optional[Cupon] = None,
    detalle: Optional[dict[str, Any]] = None,
) -> EventoCampaniaMarketing:
    return EventoCampaniaMarketing.objects.create(
        tipo=tipo,
        tercero_id=tercero_id,
        regla=regla,
        envio=envio,
        cupon=cupon,
        detalle=detalle or {},
    )


def registrar_envio(envio: EnvioMarketing) -> None:
    registrar_evento(
        TipoEventoCampaniaChoices.ENVIO,
        tercero_id=envio.tercero_id,
        regla=envio.regla,
        envio=envio,
        cupon=envio.cupon,
        detalle={"email": envio.email, "exito": envio.exito},
    )


def registrar_cupon_emitido(
    cupon: Cupon, regla: Optional[ReglaCampania] = None
) -> None:
    registrar_evento(
        TipoEventoCampaniaChoices.CUPON_EMITIDO,
        tercero_id=cupon.tercero_id,
        regla=regla,
        cupon=cupon,
        detalle={"codigo": cupon.codigo},
    )


def registrar_cupon_redimido(cupon: Cupon) -> None:
    registrar_evento(
        TipoEventoCampaniaChoices.CUPON_REDIMIDO,
        tercero_id=cupon.tercero_id,
        regla=cupon.regla,
        cupon=cupon,
        detalle={"codigo": cupon.codigo},
    )


def registrar_visita(
    tercero_id: int, origen: str, documento_id: Optional[int] = None
) -> None:
    registrar_evento(
        TipoEventoCampaniaChoices.VISITA,
        tercero_id=tercero_id,
        detalle={"origen": origen, "documento_id": documento_id},
    )


def registrar_baja(email: str, tercero_id: Optional[int] = None) -> None:
    registrar_evento(
        TipoEventoCampaniaChoices.BAJA,
        tercero_id=tercero_id,
        detalle={"email": email},
    )
