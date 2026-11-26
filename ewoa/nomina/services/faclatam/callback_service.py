"""
Callback FacLatam → estado nómina electrónica.
"""

from __future__ import annotations

from typing import Any, Optional, Tuple

from django.utils import timezone
from rest_framework.response import Response

from ewoa.inventory.models.faclatam import FaclatamPeticion, FaclatamPeticionEstado
from ewoa.nomina.models import NominaElectronicaLog
from ewoa.nomina.models.nomina_electronica import (
    EstadoEnvioNelChoices,
    NominaElectronica,
)
from ewoa.nomina.services.faclatam.constants import (
    NEL_ENDPOINTS_ENVIO,
    NEL_PAYLOAD_META_ID,
)
from ewoa.nomina.services.faclatam.respuesta_parser import NominaFaclatamRespuestaParser


def es_peticion_nomina_electronica(peticion: FaclatamPeticion) -> bool:
    endpoint = (peticion.endpoint or "").strip()
    if endpoint in NEL_ENDPOINTS_ENVIO:
        return True
    payload = peticion.payload or {}
    if payload.get(NEL_PAYLOAD_META_ID):
        return True
    if endpoint.startswith("status/") and payload.get("is_payroll"):
        return True
    return False


def _resolver_nomina_electronica_id(peticion: FaclatamPeticion) -> Optional[int]:
    payload = peticion.payload or {}
    raw = payload.get(NEL_PAYLOAD_META_ID)
    if raw is not None:
        return int(raw)
    return None


def procesar_callback_nomina_electronica(
    *,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    respuesta_final: Any,
) -> Tuple[Optional[Response], Any]:
    doc_id = _resolver_nomina_electronica_id(peticion)
    if doc_id is None:
        return None, respuesta_final
    try:
        doc = NominaElectronica.objects.using(db_name).get(pk=doc_id)
    except NominaElectronica.DoesNotExist:
        return None, respuesta_final

    request_json = doc.request_object or ""
    endpoint = (peticion.endpoint or "").strip()
    parsed = NominaFaclatamRespuestaParser().parse_callback(
        request_json,
        response_data or {},
        endpoint=endpoint,
    )
    doc.response_object = parsed.response
    doc.response_respuesta = (parsed.response_respuesta or "")[:20]
    doc.response_resultado = (parsed.response_resultado or "")[:50]
    doc.response_mensaje = (parsed.response_mensaje or "")[:4000]
    doc.reglas_rechazo = (parsed.reglas_rechazo or "")[:4000]
    doc.reglas_notificacion = (parsed.reglas_notificacion or "")[:4000]
    doc.trackid = parsed.trackid or doc.trackid
    doc.cune = parsed.cune or doc.cune
    doc.documento_xml = parsed.xml or doc.documento_xml
    doc.enviado_en = timezone.now()

    if parsed.enviado:
        doc.estado_envio = EstadoEnvioNelChoices.ENVIADO_OK
    elif parsed.en_espera_validacion or (
        parsed.procesado_anteriormente and (parsed.cune or "").strip()
    ):
        doc.estado_envio = EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION
    else:
        doc.estado_envio = EstadoEnvioNelChoices.ENVIADO_ERROR

    doc.save(using=db_name)
    NominaElectronicaLog.objects.using(db_name).create(
        nomina_electronica=doc,
        observaciones=(
            f"Callback: {parsed.response_resultado or '—'} - "
            f"{parsed.response_mensaje or 'sin mensaje'}"
        ),
    )
    from ewoa.nomina.services.faclatam.consulta_pendientes_service import (
        encolar_seguimiento_dian_tras_callback,
    )

    if peticion.company_id:
        encolar_seguimiento_dian_tras_callback(
            doc,
            company_id=int(peticion.company_id),
            using_db=db_name,
            procesado_anteriormente=parsed.procesado_anteriormente,
        )
    peticion.respuesta = response_data
    peticion_ok = (
        parsed.enviado
        or parsed.en_espera_validacion
        or (parsed.procesado_anteriormente and (parsed.cune or "").strip())
    )
    peticion.estado = (
        FaclatamPeticionEstado.COMPLETADO
        if peticion_ok
        else FaclatamPeticionEstado.ERROR
    )
    peticion.procesado_at = timezone.now()
    peticion.save(
        using=db_name,
        update_fields=["respuesta", "estado", "procesado_at", "updated_at"],
    )
    return None, respuesta_final
