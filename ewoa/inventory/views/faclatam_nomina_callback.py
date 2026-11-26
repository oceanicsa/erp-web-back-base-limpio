"""
Callback FacLatam sin document_id: nómina electrónica (NEL).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Tuple

from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.response import Response

if TYPE_CHECKING:
    from ewoa.inventory.models.faclatam import FaclatamPeticion


def procesar_nel_callback_si_aplica(
    *,
    db_name: str,
    peticion: "FaclatamPeticion",
    response_data: dict,
    respuesta_final: Any,
) -> Optional[Tuple[Optional[Response], Any]]:
    from ewoa.nomina.services.faclatam.callback_service import (
        es_peticion_nomina_electronica,
        procesar_callback_nomina_electronica,
    )
    from ewoa.nomina.services.faclatam.constants import (
        NEL_ENDPOINTS_ENVIO,
        NEL_PAYLOAD_META_ID,
    )

    if not es_peticion_nomina_electronica(peticion):
        return None
    endpoint = (peticion.endpoint or "").strip()
    payload = peticion.payload or {}
    raw_meta = payload.get(NEL_PAYLOAD_META_ID)
    requiere_meta = endpoint in NEL_ENDPOINTS_ENVIO or (
        endpoint.startswith("status/") and payload.get("is_payroll")
    )
    if requiere_meta:
        doc_id_ok = True
        if raw_meta is None:
            doc_id_ok = False
        else:
            try:
                int(raw_meta)
            except (TypeError, ValueError):
                doc_id_ok = False
        if not doc_id_ok:
            return (
                Response(
                    {
                        "detail": _(
                            "Callback NEL inválido: falta o es inválido "
                            "nel_nomina_electronica_id en el payload."
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                ),
                respuesta_final,
            )
    return procesar_callback_nomina_electronica(
        db_name=db_name,
        peticion=peticion,
        response_data=response_data,
        respuesta_final=respuesta_final,
    )
