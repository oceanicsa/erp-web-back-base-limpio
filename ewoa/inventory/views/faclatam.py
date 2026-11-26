"""
Views para Faclatam.
"""

# pylint: disable=broad-exception-caught,implicit-str-concat,logging-fstring-interpolation,protected-access,redefined-outer-name,reimported,too-many-arguments,too-many-locals

import base64
import json
import logging
import re
from typing import Any, Callable, Optional, Tuple

import requests
from django.conf import settings
from django.db import connections
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.common.models.tercero import TerceroEmail
from ewoa.core.errors.errores_certificado import (
    CertificadoCreateError,
    CertificadoEmpresaRequiredError,
    CertificadoNoPerteneceEmpresaError,
)
from ewoa.core.middleware import (
    clear_current_db_name,
    set_current_db_name,
    set_current_user,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.serializers.habilitacion_dian import SubirCertificadoManualSerializer
from ewoa.core.services.certificado_digital_service import CertificadoDigitalService
from ewoa.core.services.company_db_resolver import (
    CompanyDbResolver,
    get_company_db_name,
    get_empresa_from_default,
)
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX,
    CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
    CONFIG_HABILITACION_FACTURA_INICIAL,
    CONFIG_HABILITACION_NOTA_CREDITO_INICIAL,
    CONFIG_HABILITACION_NOTA_DEBITO_INICIAL,
    CONFIG_HABILITACION_REINTENTOS,
    CONFIG_KEYSETPRUEBAS_PREFIX,
    ENDPOINT_CONFIG_ENVIRONMENT,
    ENDPOINT_NUMBERING_RANGE,
    ENDPOINTS_CALLBACK_SIN_RESPUESTA_DIAN,
    GENERAR_NC_ND_DESDE_ESTA_SI_EXITO,
    METHOD_PUT,
)
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamDocumentoNotFoundError,
    FaclatamEmpresaRequiredError,
    FaclatamError,
    FaclatamPeticionNotFoundError,
    FaclatamValidationError,
)
from ewoa.inventory.errors.errores_resoluciones import ResolucionesValidationError
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    EstadoEnvioChoices,
)
from ewoa.inventory.models.faclatam import (
    FaclatamCallbackLog,
    FaclatamPeticion,
    FaclatamPeticionEstado,
)
from ewoa.inventory.serializers.faclatam import (
    TIPO_CONFIG_SOFTWARE_FACTURA,
    ConfigurarEmpresaFaclatamSerializer,
    ConfigurarEnvironmentFaclatamSerializer,
    ConfigurarSoftwareFaclatamSerializer,
    ConsultarDatosTerceroSerializer,
    FaclatamEnviarSerializer,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.faclatam_service import (
    CANTIDAD_FACTURAS_PRUEBAS_HABILITACION,
    ENDPOINT_INVOICE,
    FaclatamService,
    buscar_company_id_por_sqs_message_id,
    construir_eventos_siguientes_facturas_pruebas_habilitacion,
    construir_payload_pruebas_habilitacion_invoice,
    debe_reintentar_pruebas_habilitacion,
    empresa_tiene_set_pruebas_habilitacion_completo,
    encolar_config_environment_produccion,
    encolar_nc_nd_pruebas_habilitacion_desde_factura,
    es_invoice_pruebas_habilitacion,
    es_peticion_pruebas_habilitacion,
    procesar_cadena_facturas_pruebas_habilitacion_tras_exito,
    procesar_error_pruebas_habilitacion,
    wizard_habilitacion_origen_es_oceanic,
)
from ewoa.inventory.services.faclatam_setup_secuencial_service import (
    es_endpoint_config_empresa_faclatam,
    procesar_setup_faclatam_siguiente,
)
from ewoa.inventory.services.resoluciones_services import ResolucionesService
from ewoa.inventory.utils.faclatam_parsing import (
    es_dian_regla_90_documento_ya_validado,
    es_dian_send_event_autorizado,
    es_error_dian_faclatam,
    es_error_plazo_aceptacion_tacita,
    extraer_error_desde_response_dian,
    extraer_mensajes_error_send_event,
    extraer_resultado_send_event_dian,
    mensaje_usuario_plazo_aceptacion_tacita,
    parse_error_mensaje_faclatam,
)
from ewoa.inventory.utils.nit_dv import calcular_dv_nit
from ewoa.inventory.utils.nombre_tercero_faclatam import (
    separar_nombres_apellidos_faclatam,
)
from ewoa.inventory.views.resoluciones import _normalizar_detail_error

logger = logging.getLogger(__name__)

_FRASES_EVENTO_YA_REGISTRADO_CALLBACK = (
    "ya se registro",
    "ya se registró",
    "ya existe",
    "ya fue registrado",
    "evento ya procesado",
    "evento ya registrado",
)


def _mensaje_indica_evento_dian_ya_registrado(message: str) -> bool:
    mensaje_lower = (message or "").lower()
    return any(f in mensaje_lower for f in _FRASES_EVENTO_YA_REGISTRADO_CALLBACK)


def _mapear_eventos_faclatam_lista(eventos_response: list) -> list:
    return [
        {
            "dian_code": evento.get("dian_code"),
            "date": evento.get("date", ""),
            "description": evento.get("description", ""),
            "event_number": evento.get("event_number", ""),
            "time": evento.get("time", ""),
            "cude": evento.get("cude", ""),
        }
        for evento in eventos_response
    ]


def _parse_fecha_envio_evento_dian(date_issue: Any):
    if not date_issue:
        return timezone.now()
    try:
        from datetime import datetime

        return datetime.strptime(date_issue[:19], "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.get_current_timezone()
        )
    except (ValueError, TypeError):
        return timezone.now()


def _es_endpoint_consulta_eventos(endpoint: str | None) -> bool:
    return (endpoint or "").strip().lower().startswith("status/events-document/")


def _es_endpoint_envio_evento(endpoint: str | None) -> bool:
    return (endpoint or "").strip().lower() in ("send-event-data", "send-event")


def _endpoint_excluye_actualizacion_estado_envio_doc(ep: str) -> bool:
    if _es_endpoint_consulta_eventos(ep) or _es_endpoint_envio_evento(ep):
        return True
    if ep.startswith("config/") or ep == ENDPOINT_NUMBERING_RANGE.lower():
        return True
    if ep in {e.lower() for e in ENDPOINTS_CALLBACK_SIN_RESPUESTA_DIAN}:
        return True
    return False


def _endpoint_debe_actualizar_estado_envio_documento(endpoint: str | None) -> bool:
    """Solo el envío/validación del documento electrónico a DIAN debe mutar
    ``DocumentoElectronico.estado_envio``.

    Consultar eventos, enviar eventos o callbacks de config/correo no deben marcar la
    factura como ERROR/ENVIADO.
    """
    ep = (endpoint or "").strip().lower()
    if not ep:
        return True
    return not _endpoint_excluye_actualizacion_estado_envio_doc(ep)


def _fragmentos_texto_consulta_eventos_sin_eventos(
    raw_error: str, response_data: dict | None
) -> str:
    chunks = [raw_error or ""]
    if isinstance(response_data, dict):
        chunks.append(str(response_data.get("message") or ""))
        inner = response_data.get("response")
        if isinstance(inner, dict):
            chunks.append(str(inner.get("message") or ""))
    return " ".join(chunks).lower()


def _mensaje_consulta_eventos_sin_eventos(
    raw_error: str, response_data: dict | None
) -> bool:
    """
    Faclatam a menudo responde success=false cuando el CUFE no tiene eventos.
    """
    texto = _fragmentos_texto_consulta_eventos_sin_eventos(raw_error, response_data)
    if "sin eventos" in texto:
        return True
    if "no tiene" in texto and "evento" in texto:
        return True
    if "no se encontraron eventos" in texto:
        return True
    return False


def _token_autenticacion_callback_faclatam(request) -> str:
    return request.headers.get("X-Faclatam-Token") or request.headers.get(
        "Authorization", ""
    ).replace("Bearer ", "")


def _faclatam_callback_token_esperado() -> str:
    return getattr(settings, "FACLATAM_CALLBACK_TOKEN", "") or ""


def _response_callback_token_no_configurado_faclatam() -> Response:
    logger.error("[CALLBACK] FACLATAM_CALLBACK_TOKEN no configurado")
    return Response(
        {"error": "Configuración de seguridad no disponible"},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def _response_callback_token_invalido_faclatam(request) -> Response:
    logger.warning(
        "[CALLBACK] Token inválido - IP: %s",
        request.META.get("REMOTE_ADDR", "N/A"),
    )
    return Response(
        {"error": "Token de autenticación inválido"},
        status=status.HTTP_401_UNAUTHORIZED,
    )


def _validar_token_callback_faclatam(request) -> Optional[Response]:
    token = _token_autenticacion_callback_faclatam(request)
    expected_token = _faclatam_callback_token_esperado()
    if not expected_token:
        return _response_callback_token_no_configurado_faclatam()
    if token != expected_token:
        return _response_callback_token_invalido_faclatam(request)
    return None


def _response_callback_falta_sqs_message_id() -> Response:
    logger.error("[CALLBACK] sqs_message_id no proporcionado")
    return Response(
        {"error": "sqs_message_id es requerido"},
        status=status.HTTP_400_BAD_REQUEST,
    )


def _response_callback_falta_company_id() -> Response:
    logger.error("[CALLBACK] company_id no proporcionado en el callback")
    return Response(
        {"error": "company_id es requerido en el callback"},
        status=status.HTTP_400_BAD_REQUEST,
    )


def _company_id_callback_resuelto_desde_sqs(
    company_id: Any, sqs_message_id: Optional[str]
) -> Any:
    if company_id or not sqs_message_id:
        return company_id
    resuelto = buscar_company_id_por_sqs_message_id(sqs_message_id)
    if resuelto:
        logger.warning(
            "[CALLBACK] company_id ausente en body; resuelto por sqs_message_id=%s -> %s",
            sqs_message_id,
            resuelto,
        )
    return resuelto


def _extraer_identificadores_callback_faclatam(
    request,
) -> Tuple[Optional[str], Optional[Any], Optional[Response]]:
    sqs_message_id = request.data.get("sqs_message_id")
    company_id = _company_id_callback_resuelto_desde_sqs(
        request.data.get("company_id"), sqs_message_id
    )

    if not sqs_message_id:
        return None, None, _response_callback_falta_sqs_message_id()
    if not company_id:
        return None, None, _response_callback_falta_company_id()

    return sqs_message_id, company_id, None


def _response_peticion_callback_no_encontrada(
    sqs_message_id: str, company_id: Any, db_name: str
) -> Response:
    logger.error(
        "[CALLBACK] Petición no encontrada - sqs_message_id=%s, "
        "company_id=%s, DB=%s",
        sqs_message_id,
        company_id,
        db_name,
    )
    return Response(
        {
            "error": "Petición no encontrada",
            "sqs_message_id": sqs_message_id,
            "company_id": company_id,
        },
        status=status.HTTP_404_NOT_FOUND,
    )


def _cargar_peticion_faclatam_desde_db(
    db_name: str,
    sqs_message_id: str,
    company_id: Any,
) -> Tuple[Optional[Response], Optional[FaclatamPeticion], Optional[int]]:
    try:
        peticion = FaclatamPeticion.objects.using(db_name).get(
            sqs_message_id=sqs_message_id
        )
        document_id = peticion.documento_id
        logger.info(
            "[CALLBACK] Petición encontrada en DB '%s': "
            "id=%s, company_id=%s, document_id=%s",
            db_name,
            peticion.id,
            company_id,
            document_id,
        )
        return None, peticion, document_id
    except FaclatamPeticion.DoesNotExist:
        return (
            _response_peticion_callback_no_encontrada(
                sqs_message_id, company_id, db_name
            ),
            None,
            None,
        )
    except Exception as e:
        logger.error(
            "[CALLBACK] Error al buscar petición en DB '%s': %s",
            db_name,
            str(e),
            exc_info=True,
        )
        return (
            Response(
                {"error": f"Error al buscar petición: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ),
            None,
            None,
        )


def _cargar_peticion_callback_faclatam(
    company_id: Any,
    sqs_message_id: str,
) -> Tuple[
    Optional[Response], Optional[str], Optional[FaclatamPeticion], Optional[int]
]:
    try:
        db_name = CompanyDbResolver.resolve_company_db(company_id)
        set_current_db_name(db_name)
        err, peticion, document_id = _cargar_peticion_faclatam_desde_db(
            db_name, sqs_message_id, company_id
        )
        if err is not None:
            return err, None, None, None
        return None, db_name, peticion, document_id
    except Exception as e:
        logger.error(
            "[CALLBACK] Error al resolver tenant company_id=%s: %s",
            company_id,
            str(e),
            exc_info=True,
        )
        return (
            Response(
                {"error": f"Error al resolver empresa: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ),
            None,
            None,
            None,
        )


def _payload_faclatam_callback_log(request) -> dict:
    if hasattr(request.data, "items"):
        return dict(request.data)
    return {"raw": str(request.data)}


def _registrar_faclatam_callback_log(
    db_name: str,
    request,
    peticion: FaclatamPeticion,
    company_id: Any,
    sqs_message_id: str,
) -> None:
    try:
        payload_log = _payload_faclatam_callback_log(request)
        FaclatamCallbackLog.objects.using(db_name).create(
            peticion_id=peticion.id,
            company_id=company_id,
            sqs_message_id=sqs_message_id,
            document_id=peticion.documento_id,
            endpoint=(peticion.endpoint or "").strip() or None,
            estado=(request.data.get("estado") or "").strip() or None,
            payload=payload_log,
        )
    except Exception as log_err:
        logger.warning(
            "[CALLBACK] No se pudo guardar FaclatamCallbackLog: %s",
            str(log_err),
            exc_info=True,
        )


def _mensaje_dian_callback_para_endpoint(
    endpoint_peticion: str,
    response_data_callback: dict,
    mensaje_dian: str,
    lista_dian: list,
) -> Tuple[str, list]:
    if mensaje_dian or not _es_endpoint_envio_evento(endpoint_peticion):
        return mensaje_dian, lista_dian
    return extraer_mensajes_error_send_event(response_data_callback)


def _leer_estado_y_errores_dian_callback_faclatam(
    request,
    peticion: FaclatamPeticion,
) -> Tuple[str, dict, str, list, bool]:
    callback_estado = (request.data.get("estado") or "").strip().upper()
    response_data_callback = (
        request.data.get("response") or request.data.get("respuesta") or {}
    )
    mensaje_dian, lista_dian = extraer_error_desde_response_dian(response_data_callback)
    regla_90_ya_validado = es_dian_regla_90_documento_ya_validado(
        response_data_callback
    )
    endpoint_peticion = (peticion.endpoint or "").strip()
    mensaje_dian, lista_dian = _mensaje_dian_callback_para_endpoint(
        endpoint_peticion, response_data_callback, mensaje_dian, lista_dian
    )
    return (
        callback_estado,
        response_data_callback,
        mensaje_dian,
        lista_dian,
        regla_90_ya_validado,
    )


def _callback_regla_90_ignora_mensaje_dian(
    callback_estado: str,
    regla_90_ya_validado: bool,
    sqs_message_id: str,
    document_id: Optional[int],
) -> Optional[Tuple[str, str, str, dict, str, list]]:
    if not regla_90_ya_validado:
        return None
    logger.info(
        "[CALLBACK] Regla 90 idempotente: documento ya validado por DIAN "
        "(sqs_message_id=%s, document_id=%s)",
        sqs_message_id,
        document_id,
    )
    return callback_estado, "", "", {}, "", []


def _callback_estado_desde_mensaje_dian_faclatam(
    callback_estado: str,
    mensaje_dian: str,
    lista_dian: list,
) -> Tuple[str, str, str, dict, str, list]:
    error_parseado = (
        {"message": mensaje_dian, "errors": {"ResponseDian": lista_dian}}
        if lista_dian
        else {}
    )
    return (
        FaclatamPeticionEstado.ERROR,
        mensaje_dian,
        mensaje_dian,
        error_parseado,
        mensaje_dian,
        lista_dian,
    )


def _aplicar_mensaje_dian_al_estado_callback_faclatam(
    *,
    callback_estado: str,
    mensaje_dian: str,
    lista_dian: list,
    regla_90_ya_validado: bool,
    request,
    sqs_message_id: str,
    document_id: Optional[int],
) -> Tuple[str, str, str, dict, str, list]:
    if mensaje_dian and callback_estado not in (
        FaclatamPeticionEstado.ERROR,
        FaclatamPeticionEstado.TIMEOUT,
    ):
        regla_90 = _callback_regla_90_ignora_mensaje_dian(
            callback_estado, regla_90_ya_validado, sqs_message_id, document_id
        )
        if regla_90 is not None:
            return regla_90
        return _callback_estado_desde_mensaje_dian_faclatam(
            callback_estado, mensaje_dian, lista_dian
        )

    raw_error, mensaje_legible, error_parseado = _legible_desde_error_mensaje_callback(
        request
    )
    return (
        callback_estado,
        raw_error,
        mensaje_legible,
        error_parseado,
        mensaje_dian,
        lista_dian,
    )


def _legible_desde_error_mensaje_callback(request) -> Tuple[str, str, dict]:
    raw_error = request.data.get("error_mensaje") or ""
    mensaje_legible, error_parseado = parse_error_mensaje_faclatam(raw_error)
    return raw_error, mensaje_legible, error_parseado


def _mensaje_success_false_idempotente_faclatam(msg_lower: str) -> bool:
    return ("ya fue enviado" in msg_lower and "anterior" in msg_lower) or (
        "se registra en la base de datos" in msg_lower
    )


def _success_false_trata_como_completado_faclatam(
    endpoint_peticion: str,
    msg: str,
    msg_lower: str,
    response_data_callback: dict,
) -> bool:
    if _es_endpoint_consulta_eventos(
        endpoint_peticion
    ) and _mensaje_consulta_eventos_sin_eventos(msg, response_data_callback):
        return True
    if _mensaje_success_false_idempotente_faclatam(msg_lower):
        return True
    if _es_endpoint_envio_evento(endpoint_peticion) and es_dian_send_event_autorizado(
        response_data_callback
    ):
        return True
    return False


def _estado_callback_cuando_success_false(
    endpoint_peticion: str,
    msg: str,
    msg_lower: str,
    response_data_callback: dict,
) -> str:
    if _success_false_trata_como_completado_faclatam(
        endpoint_peticion, msg, msg_lower, response_data_callback
    ):
        return FaclatamPeticionEstado.COMPLETADO
    return FaclatamPeticionEstado.ERROR


def _detalles_extra_mensaje_success_false_faclatam(
    response_data_callback: dict,
) -> list:
    extra_bits = []
    exp = response_data_callback.get("expiration_date")
    if isinstance(exp, dict) and exp.get("date"):
        extra_bits.append(f"vencimiento: {exp.get('date')}")
    elif exp is not None:
        extra_bits.append(f"vencimiento: {exp}")
    cdl = response_data_callback.get("certificate_days_left")
    if cdl is not None:
        extra_bits.append(f"días certificado: {cdl}")
    return extra_bits


def _construir_raw_error_success_false_faclatam(
    msg: str, response_data_callback: dict
) -> str:
    raw_error = msg or "Operación Faclatam no exitosa (success=false)"
    extra_bits = _detalles_extra_mensaje_success_false_faclatam(response_data_callback)
    if extra_bits:
        raw_error = f"{raw_error} ({'; '.join(extra_bits)})"
    return raw_error


def _callback_requiere_ajuste_success_false(
    callback_estado: str, response_data_callback: Any
) -> bool:
    if not isinstance(response_data_callback, dict):
        return False
    if response_data_callback.get("success") is not False:
        return False
    return callback_estado not in (
        FaclatamPeticionEstado.ERROR,
        FaclatamPeticionEstado.TIMEOUT,
    )


def _ajustar_callback_faclatam_response_success_false(
    *,
    callback_estado: str,
    response_data_callback: dict,
    peticion: FaclatamPeticion,
) -> Tuple[bool, str, str, str, dict]:
    if not _callback_requiere_ajuste_success_false(
        callback_estado, response_data_callback
    ):
        return False, callback_estado, "", "", {}

    msg = (response_data_callback.get("message") or "").strip()
    msg_lower = msg.lower()
    endpoint_peticion = (peticion.endpoint or "").strip()
    callback_estado = _estado_callback_cuando_success_false(
        endpoint_peticion, msg, msg_lower, response_data_callback
    )

    raw_error = _construir_raw_error_success_false_faclatam(msg, response_data_callback)
    mensaje_legible, error_parseado = parse_error_mensaje_faclatam(raw_error)
    error_parseado = _error_parseado_success_false_faclatam(
        mensaje_legible, raw_error, error_parseado, response_data_callback
    )
    return True, callback_estado, raw_error, mensaje_legible, error_parseado


def _error_parseado_success_false_faclatam(
    mensaje_legible: str,
    raw_error: str,
    error_parseado: dict,
    response_data_callback: dict,
) -> dict:
    if error_parseado:
        return error_parseado
    return {
        "message": mensaje_legible or raw_error,
        "response": response_data_callback,
    }


def _fusionar_ajuste_success_false_callback_faclatam(
    callback_estado: str,
    raw_error: str,
    mensaje_legible: str,
    error_parseado: dict,
    ajuste_success_false: Tuple[bool, str, str, str, dict],
) -> Tuple[str, str, str, dict]:
    aplico_sf, estado_sf, raw_sf, msg_sf, err_sf = ajuste_success_false
    if not aplico_sf:
        return callback_estado, raw_error, mensaje_legible, error_parseado
    return estado_sf, raw_sf, msg_sf, err_sf


def _refinar_consulta_eventos_error_a_completado(
    callback_estado: str,
    endpoint_peticion: str,
    raw_error: str,
    response_data_callback: dict,
) -> str:
    if callback_estado != FaclatamPeticionEstado.ERROR:
        return callback_estado
    if not _es_endpoint_consulta_eventos(endpoint_peticion):
        return callback_estado
    if not _mensaje_consulta_eventos_sin_eventos(raw_error, response_data_callback):
        return callback_estado
    return FaclatamPeticionEstado.COMPLETADO


def _refinar_envio_evento_autorizado_a_completado(
    callback_estado: str,
    endpoint_peticion: str,
    response_data_callback: dict,
    raw_error: str,
    mensaje_legible: str,
    mensaje_dian: str,
    peticion_id: int,
) -> str:
    if callback_estado != FaclatamPeticionEstado.ERROR:
        return callback_estado
    if not _es_endpoint_envio_evento(endpoint_peticion):
        return callback_estado
    if not es_dian_send_event_autorizado(response_data_callback):
        return callback_estado
    if es_error_plazo_aceptacion_tacita(
        raw_error, mensaje_legible, response_data_callback, mensaje_dian
    ):
        return callback_estado
    logger.info(
        "[CALLBACK] Evento DIAN autorizado pese a success=false/ERROR Faclatam - "
        "peticion_id=%s endpoint=%s",
        peticion_id,
        endpoint_peticion,
    )
    return FaclatamPeticionEstado.COMPLETADO


def _aplicar_plazo_tacita_al_estado_callback(
    callback_estado: str,
    endpoint_peticion: str,
    raw_error: str,
    mensaje_legible: str,
    response_data_callback: dict,
    mensaje_dian: str,
) -> Tuple[str, str, str]:
    if not es_error_plazo_aceptacion_tacita(
        raw_error, mensaje_legible, response_data_callback, mensaje_dian
    ):
        return callback_estado, raw_error, mensaje_legible
    mensaje_tacita = mensaje_usuario_plazo_aceptacion_tacita()
    if _es_endpoint_envio_evento(endpoint_peticion):
        return FaclatamPeticionEstado.ERROR, mensaje_tacita, mensaje_tacita
    return callback_estado, raw_error, mensaje_tacita


def _refinar_regla_90_callback_a_completado(
    callback_estado: str,
    regla_90_ya_validado: bool,
    endpoint_peticion: str,
    peticion_id: int,
    document_id: Optional[int],
) -> Tuple[str, str, str, dict]:
    if not regla_90_ya_validado:
        return callback_estado, None, None, None
    if callback_estado not in (
        FaclatamPeticionEstado.ERROR,
        FaclatamPeticionEstado.TIMEOUT,
    ):
        return callback_estado, None, None, None
    if not _endpoint_debe_actualizar_estado_envio_documento(endpoint_peticion):
        return callback_estado, None, None, None
    logger.info(
        "[CALLBACK] Regla 90 idempotente: callback tratado como COMPLETADO "
        "(peticion_id=%s, document_id=%s)",
        peticion_id,
        document_id,
    )
    return FaclatamPeticionEstado.COMPLETADO, "", "", {}


def _refinar_estado_callback_faclatam_post_dian(
    *,
    callback_estado: str,
    endpoint_peticion: str,
    response_data_callback: dict,
    raw_error: str,
    mensaje_legible: str,
    error_parseado: dict,
    mensaje_dian: str,
    regla_90_ya_validado: bool,
    peticion: FaclatamPeticion,
    document_id: Optional[int],
) -> Tuple[str, str, str, dict]:
    callback_estado, raw_error, mensaje_legible = (
        _refinar_estado_callback_antes_regla_90(
            callback_estado,
            endpoint_peticion,
            response_data_callback,
            raw_error,
            mensaje_legible,
            mensaje_dian,
            peticion.id,
        )
    )
    return _aplicar_refinamiento_regla_90_estado_callback(
        callback_estado,
        raw_error,
        mensaje_legible,
        error_parseado,
        regla_90_ya_validado,
        endpoint_peticion,
        peticion.id,
        document_id,
    )


def _refinar_estado_callback_antes_regla_90(
    callback_estado: str,
    endpoint_peticion: str,
    response_data_callback: dict,
    raw_error: str,
    mensaje_legible: str,
    mensaje_dian: str,
    peticion_id: int,
) -> Tuple[str, str, str]:
    callback_estado = _refinar_consulta_eventos_error_a_completado(
        callback_estado, endpoint_peticion, raw_error, response_data_callback
    )
    callback_estado = _refinar_envio_evento_autorizado_a_completado(
        callback_estado,
        endpoint_peticion,
        response_data_callback,
        raw_error,
        mensaje_legible,
        mensaje_dian,
        peticion_id,
    )
    return _aplicar_plazo_tacita_al_estado_callback(
        callback_estado,
        endpoint_peticion,
        raw_error,
        mensaje_legible,
        response_data_callback,
        mensaje_dian,
    )


def _aplicar_refinamiento_regla_90_estado_callback(
    callback_estado: str,
    raw_error: str,
    mensaje_legible: str,
    error_parseado: dict,
    regla_90_ya_validado: bool,
    endpoint_peticion: str,
    peticion_id: int,
    document_id: Optional[int],
) -> Tuple[str, str, str, dict]:
    estado_r90, raw_r90, msg_r90, err_r90 = _refinar_regla_90_callback_a_completado(
        callback_estado,
        regla_90_ya_validado,
        endpoint_peticion,
        peticion_id,
        document_id,
    )
    if raw_r90 is None:
        return callback_estado, raw_error, mensaje_legible, error_parseado
    return estado_r90, raw_r90, msg_r90, err_r90


def _aplicar_error_mensaje_header_callback(
    err_header: str,
    mensaje_legible: str,
    response_data_callback: dict,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> Optional[Tuple[str, str, dict]]:
    if not err_header:
        return None
    if es_error_plazo_aceptacion_tacita(
        err_header, mensaje_legible, response_data_callback
    ):
        return None
    raw_error = err_header
    mensaje_legible, error_parseado = parse_error_fn(raw_error)
    return raw_error, mensaje_legible, error_parseado


def _aplicar_tacita_en_errores_callback(
    raw_error: str,
    mensaje_legible: str,
    response_data_callback: dict,
    mensaje_dian: str,
) -> Optional[Tuple[str, str, dict]]:
    if not es_error_plazo_aceptacion_tacita(
        raw_error, mensaje_legible, response_data_callback, mensaje_dian
    ):
        return None
    mensaje_tacita = mensaje_usuario_plazo_aceptacion_tacita()
    return mensaje_tacita, mensaje_tacita, {}


def _aplicar_timeout_sin_mensaje_legible_callback(
    callback_estado: str,
    raw_error: str,
    mensaje_legible: str,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> Optional[Tuple[str, str, dict]]:
    if callback_estado != FaclatamPeticionEstado.TIMEOUT:
        return None
    if (mensaje_legible or "").strip():
        return None
    raw_error = raw_error or ""
    mensaje_legible, error_parseado = parse_error_fn(raw_error)
    return raw_error, mensaje_legible, error_parseado


def _ajustar_errores_callback_estado_error_o_timeout(
    callback_estado: str,
    request,
    raw_error: str,
    mensaje_legible: str,
    error_parseado: dict,
    response_data_callback: dict,
    mensaje_dian: str,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> Tuple[str, str, dict]:
    if callback_estado not in (
        FaclatamPeticionEstado.ERROR,
        FaclatamPeticionEstado.TIMEOUT,
    ):
        return raw_error, mensaje_legible, error_parseado

    err_header = (request.data.get("error_mensaje") or "").strip()
    ajuste = _primer_ajuste_error_callback_disponible(
        callback_estado,
        err_header,
        raw_error,
        mensaje_legible,
        response_data_callback,
        mensaje_dian,
        parse_error_fn,
    )
    if ajuste is not None:
        raw_error, mensaje_legible, error_parseado = ajuste
    return raw_error, mensaje_legible, error_parseado


def _primer_ajuste_error_callback_disponible(
    callback_estado: str,
    err_header: str,
    raw_error: str,
    mensaje_legible: str,
    response_data_callback: dict,
    mensaje_dian: str,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> Optional[Tuple[str, str, dict]]:
    ajuste = _aplicar_error_mensaje_header_callback(
        err_header, mensaje_legible, response_data_callback, parse_error_fn
    )
    if ajuste is not None:
        return ajuste
    ajuste = _aplicar_tacita_en_errores_callback(
        raw_error, mensaje_legible, response_data_callback, mensaje_dian
    )
    if ajuste is not None:
        return ajuste
    return _aplicar_timeout_sin_mensaje_legible_callback(
        callback_estado, raw_error, mensaje_legible, parse_error_fn
    )


def _respuesta_body_callback_request(request, error_parseado: dict):
    respuesta_base = request.data.get("response") or request.data.get("respuesta") or {}
    if error_parseado:
        return {**respuesta_base, "error_parseado": error_parseado}
    return respuesta_base


def _guardar_peticion_callback_estado_error_o_timeout(
    peticion: FaclatamPeticion,
    db_name: str,
    callback_estado: str,
    mensaje_legible: str,
    raw_error: str,
    error_parseado: dict,
    request,
    sqs_message_id: str,
) -> None:
    peticion.estado = callback_estado
    peticion.error_mensaje = (
        mensaje_legible or raw_error or f"Estado: {callback_estado}"
    )
    peticion.respuesta = _respuesta_body_callback_request(request, error_parseado)
    peticion.procesado_at = timezone.now()
    peticion.save(
        using=db_name,
        update_fields=[
            "estado",
            "error_mensaje",
            "respuesta",
            "procesado_at",
            "updated_at",
        ],
    )
    logger.info(
        "[CALLBACK] Petición actualizada con estado %s - sqs_message_id=%s, peticion_id=%s",
        callback_estado,
        sqs_message_id,
        peticion.id,
    )


def _documento_electronico_reciente_callback(db_name: str, document_id: int):
    return (
        DocumentoElectronico.objects.using(db_name)
        .filter(documento_id=document_id)
        .order_by("-created_at")
        .first()
    )


def _persistir_estado_envio_error_doc_electronico(
    db_name: str, doc_elec, document_id: int
) -> None:
    doc_elec.estado_envio = EstadoEnvioChoices.ERROR
    doc_elec.save(
        using=db_name,
        update_fields=["estado_envio", "updated_at"],
    )
    logger.info(
        "[CALLBACK] DocumentoElectronico actualizado a estado ERROR - "
        "document_id=%s, doc_electronico_id=%s",
        document_id,
        doc_elec.id,
    )


def _marcar_documento_electronico_error_callback_si_aplica(
    db_name: str,
    document_id: Optional[int],
    endpoint_peticion: str,
) -> None:
    if document_id is None:
        return
    if not _endpoint_debe_actualizar_estado_envio_documento(endpoint_peticion):
        logger.info(
            "[CALLBACK] Se omite actualizar estado_envio (endpoint=%s) - "
            "document_id=%s permanece con su estado DIAN",
            endpoint_peticion,
            document_id,
        )
        return
    try:
        doc_elec = _documento_electronico_reciente_callback(db_name, document_id)
        if doc_elec is None:
            return
        _persistir_estado_envio_error_doc_electronico(db_name, doc_elec, document_id)
    except Exception as e:
        logger.warning(
            "[CALLBACK] No se pudo actualizar estado_envio a ERROR para document_id=%s: %s",
            document_id,
            str(e),
            exc_info=True,
        )


def _sufijo_numero_documento_callback(db_name: str, document_id: Optional[int]) -> str:
    if document_id is None:
        return ""
    doc = (
        Documento.objects.using(db_name)
        .filter(id=document_id)
        .values("prefijo", "numero_documento")
        .first()
    )
    if not doc:
        return ""
    return f" {doc['prefijo']}-{doc['numero_documento']}"


def _notificacion_error_callback_endpoint_eventos(
    nivel: str,
    endpoint_peticion: str,
    mensaje_legible: str,
    raw_error: str,
) -> Optional[Tuple[str, str, str]]:
    if _es_endpoint_consulta_eventos(endpoint_peticion):
        return (
            nivel,
            "Error en consulta de eventos",
            mensaje_legible or raw_error or "Error al consultar eventos del documento",
        )
    if _es_endpoint_envio_evento(endpoint_peticion):
        return (
            nivel,
            "Error al enviar evento DIAN",
            mensaje_legible or raw_error or "Error al enviar el evento a la DIAN",
        )
    return None


def _notificacion_error_callback_factura_dian(
    nivel: str,
    titulo: str,
    callback_estado: str,
    mensaje_dian: str,
    raw_error: str,
    document_id: Optional[int],
    db_name: str,
) -> Optional[Tuple[str, str, str]]:
    tiene_error_dian = bool(mensaje_dian) or es_error_dian_faclatam(raw_error)
    if callback_estado != FaclatamPeticionEstado.ERROR or not tiene_error_dian:
        return None
    numero_doc = _sufijo_numero_documento_callback(db_name, document_id)
    mensaje = (
        f"No fue posible procesar la factura{numero_doc} en la DIAN. "
        "Revise el log en Información Electrónica."
    )
    return nivel, titulo, mensaje


def _nivel_titulo_mensaje_notificacion_callback_error(
    callback_estado: str,
    endpoint_peticion: str,
    mensaje_legible: str,
    raw_error: str,
    mensaje_dian: str,
    document_id: Optional[int],
    db_name: str,
) -> Tuple[str, str, str]:
    nivel = "error" if callback_estado == FaclatamPeticionEstado.ERROR else "warning"
    por_endpoint = _notificacion_error_callback_endpoint_eventos(
        nivel, endpoint_peticion, mensaje_legible, raw_error
    )
    if por_endpoint is not None:
        return por_endpoint

    titulo = (
        "Error en procesamiento"
        if callback_estado == FaclatamPeticionEstado.ERROR
        else "Timeout en procesamiento"
    )
    por_dian = _notificacion_error_callback_factura_dian(
        nivel,
        titulo,
        callback_estado,
        mensaje_dian,
        raw_error,
        document_id,
        db_name,
    )
    if por_dian is not None:
        return por_dian

    mensaje = mensaje_legible or raw_error or f"Estado: {callback_estado}"
    return nivel, titulo, mensaje


def _notificar_empresa_callback_error_o_timeout(
    company_id: Any,
    callback_estado: str,
    endpoint_peticion: str,
    mensaje_legible: str,
    raw_error: str,
    mensaje_dian: str,
    document_id: Optional[int],
    db_name: str,
) -> None:
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_empresa

        nivel, titulo, mensaje = _nivel_titulo_mensaje_notificacion_callback_error(
            callback_estado,
            endpoint_peticion,
            mensaje_legible,
            raw_error,
            mensaje_dian,
            document_id,
            db_name,
        )
        enviar_notificacion_empresa(
            empresa_id=company_id,
            titulo=titulo,
            mensaje=mensaje,
            nivel=nivel,
        )
    except Exception as e:
        logger.warning(
            "[CALLBACK] Error al enviar notificación WebSocket (error/timeout): %s",
            str(e),
            exc_info=True,
        )


def _response_data_callback_faclatam(request) -> Any:
    return request.data.get("response") or request.data.get("respuesta") or request.data


def _persistir_xml_documento_callback_faclatam(
    db_name: str,
    document_id: int,
    response_data: dict,
    contexto_log: str,
) -> None:
    if not isinstance(response_data, dict):
        return
    try:
        from ewoa.inventory.services.documento_electronico_services import (
            DocumentoElectronicoService,
        )

        DocumentoElectronicoService.persistir_documento_xml_desde_respuesta_faclatam(
            db_alias=db_name,
            document_id=document_id,
            response_data=response_data,
        )
    except Exception as e:
        logger.warning(
            "[CALLBACK] No se pudo persistir XML de %s - document_id=%s error=%s",
            contexto_log,
            document_id,
            str(e),
        )


def _mensaje_fallo_envio_evento_callback(
    respuesta_final: dict, response_data: Any
) -> str:
    if es_error_plazo_aceptacion_tacita(respuesta_final, response_data):
        return mensaje_usuario_plazo_aceptacion_tacita()
    return (respuesta_final.get("message") or "").strip() or (
        "Error al enviar el evento a la DIAN"
    )


def _persistir_peticion_envio_evento_rechazado(
    peticion: FaclatamPeticion,
    db_name: str,
    mensaje_fallo: str,
) -> None:
    peticion.estado = FaclatamPeticionEstado.ERROR
    peticion.error_mensaje = mensaje_fallo
    peticion.procesado_at = timezone.now()
    peticion.save(
        using=db_name,
        update_fields=[
            "estado",
            "error_mensaje",
            "respuesta",
            "procesado_at",
            "updated_at",
        ],
    )


def _notificar_envio_evento_rechazado_callback(
    company_id: Any, mensaje_fallo: str
) -> None:
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_empresa

        enviar_notificacion_empresa(
            empresa_id=company_id,
            titulo="Error al enviar evento DIAN",
            mensaje=mensaje_fallo,
            nivel="error",
        )
    except Exception as e:
        logger.warning(
            "[CALLBACK] Error al enviar notificación WebSocket (evento fallido): %s",
            str(e),
            exc_info=True,
        )


def _respuesta_si_envio_evento_rechazado_en_callback(
    peticion: FaclatamPeticion,
    db_name: str,
    company_id: Any,
    respuesta_final: Any,
    response_data: Any,
    sqs_message_id: str,
) -> Optional[Response]:
    envio_evento_fallido = (
        isinstance(respuesta_final, dict) and respuesta_final.get("success") is False
    )
    if not envio_evento_fallido:
        return None

    mensaje_fallo = _mensaje_fallo_envio_evento_callback(respuesta_final, response_data)
    _persistir_peticion_envio_evento_rechazado(peticion, db_name, mensaje_fallo)
    _notificar_envio_evento_rechazado_callback(company_id, mensaje_fallo)
    return _response_callback_faclatam_200(
        sqs_message_id, "Callback procesado (evento rechazado)"
    )


def _response_callback_faclatam_200(sqs_message_id: str, message: str) -> Response:
    return Response(
        {"message": message, "sqs_message_id": sqs_message_id},
        status=status.HTTP_200_OK,
    )


def _ejecutar_post_exito_pruebas_habilitacion_callback(
    peticion: FaclatamPeticion,
    company_id: Any,
    response_data: Any,
    db_name: str,
    respuesta_final: Any,
) -> bool:
    """Tras éxito Faclatam en pruebas de habilitación: cadena de facturas, NC/ND.

    Devuelve False si la DIAN rechazó (petición en ERROR, sin marcar COMPLETADO).
    """
    if not es_peticion_pruebas_habilitacion(peticion):
        return True
    if debe_reintentar_pruebas_habilitacion(peticion, "", response_data):
        mensaje_dian, _ = extraer_error_desde_response_dian(
            response_data if isinstance(response_data, dict) else {}
        )
        peticion.estado = FaclatamPeticionEstado.ERROR
        peticion.error_mensaje = (
            mensaje_dian or "La DIAN rechazó el documento de pruebas"
        )
        peticion.respuesta = respuesta_final
        peticion.procesado_at = timezone.now()
        peticion.save(
            using=db_name,
            update_fields=[
                "estado",
                "error_mensaje",
                "respuesta",
                "procesado_at",
                "updated_at",
            ],
        )
        procesar_error_pruebas_habilitacion(
            company_id,
            endpoint=(peticion.endpoint or "").strip() or None,
        )
        return False

    encolo_siguiente = procesar_cadena_facturas_pruebas_habilitacion_tras_exito(
        peticion, company_id
    )
    if (
        not encolo_siguiente
        and es_invoice_pruebas_habilitacion(peticion)
        and (peticion.payload or {}).get(GENERAR_NC_ND_DESDE_ESTA_SI_EXITO)
    ):
        encolar_nc_nd_pruebas_habilitacion_desde_factura(
            company_id, peticion, response_data
        )
    return True


def _callback_completado_debe_guardar_respuesta_final(endpoint: str) -> bool:
    if endpoint.startswith("status/events-document/"):
        return False
    return endpoint not in ("send-event-data", "send-event")


def _marcar_peticion_callback_completada(
    peticion: FaclatamPeticion,
    db_name: str,
    endpoint: str,
    respuesta_final: Any,
) -> None:
    peticion.estado = FaclatamPeticionEstado.COMPLETADO
    if _callback_completado_debe_guardar_respuesta_final(endpoint):
        peticion.respuesta = respuesta_final
    peticion.procesado_at = timezone.now()
    peticion.save(
        using=db_name,
        update_fields=["estado", "respuesta", "procesado_at", "updated_at"],
    )


def _notificacion_exito_callback_estado_anomalo(
    callback_estado: str,
    request,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> Optional[Tuple[str, str, str]]:
    if (
        "error" in callback_estado.lower()
        or callback_estado == FaclatamPeticionEstado.ERROR
    ):
        raw_err = request.data.get("error_mensaje") or "Error desconocido"
        mensaje_legible, _ = parse_error_fn(raw_err)
        return (
            "error",
            "Error en procesamiento Faclatam",
            f"Error al procesar la petición: {mensaje_legible or raw_err}",
        )
    if (
        "timeout" in callback_estado.lower()
        or callback_estado == FaclatamPeticionEstado.TIMEOUT
    ):
        return (
            "warning",
            "Timeout en procesamiento Faclatam",
            "La petición ha excedido el tiempo de espera",
        )
    return None


def _notificacion_exito_callback_operacion_ok(
    endpoint_lower: str,
    document_id: Optional[int],
    db_name: str,
) -> Tuple[str, str, str]:
    if "send-event" in endpoint_lower:
        return (
            "success",
            "Evento enviado",
            "El evento DIAN se ha enviado correctamente",
        )
    if document_id is not None:
        numero_doc = _sufijo_numero_documento_callback(db_name, document_id)
        return (
            "success",
            "Documento procesado",
            f"El documento electrónico{numero_doc} ha sido procesado exitosamente",
        )
    return (
        "success",
        "Consulta completada",
        "La operación se ha completado exitosamente",
    )


def _nivel_titulo_mensaje_notificacion_exito_callback(
    callback_estado: str,
    endpoint_lower: str,
    document_id: Optional[int],
    db_name: str,
    request,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> Tuple[str, str, str]:
    anomalo = _notificacion_exito_callback_estado_anomalo(
        callback_estado, request, parse_error_fn
    )
    if anomalo is not None:
        return anomalo
    return _notificacion_exito_callback_operacion_ok(
        endpoint_lower, document_id, db_name
    )


def _omitir_notificacion_exito_callback_faclatam(endpoint: str) -> bool:
    return endpoint.startswith("status/events-document/") or endpoint.startswith(
        "config/"
    )


def _notificar_exito_callback_faclatam_si_corresponde(
    company_id: Any,
    endpoint: str,
    callback_estado: str,
    document_id: Optional[int],
    db_name: str,
    request,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> None:
    if _omitir_notificacion_exito_callback_faclatam(endpoint):
        return
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_empresa

        nivel, titulo, mensaje = _nivel_titulo_mensaje_notificacion_exito_callback(
            callback_estado,
            endpoint.lower(),
            document_id,
            db_name,
            request,
            parse_error_fn,
        )
        enviar_notificacion_empresa(
            empresa_id=company_id,
            titulo=titulo,
            mensaje=mensaje,
            nivel=nivel,
        )
    except Exception as e:
        logger.warning(
            "[CALLBACK] Error al enviar notificación WebSocket: %s",
            str(e),
            exc_info=True,
        )


def _callback_exito_rama_numbering_range(
    view,
    *,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    respuesta_final: Any,
) -> Tuple[Optional[Response], Any]:
    logger.info(
        "[CALLBACK] Procesando callback numbering-range - "
        "encolar config/resolution si éxito"
    )
    resp = view._procesar_callback_resolucion(
        db_name, peticion, response_data, sqs_message_id
    )
    if resp is not None:
        return resp, respuesta_final
    return None, respuesta_final


def _callback_exito_rama_consulta_eventos_cufe(
    view,
    *,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    document_id: Optional[int],
    company_id: Optional[int],
) -> Tuple[Optional[Response], Any]:
    view._procesar_callback_eventos_cufe(
        db_name,
        peticion,
        response_data,
        sqs_message_id,
        document_id,
        company_id,
    )
    respuesta_final = peticion.respuesta
    if document_id is not None:
        _persistir_xml_documento_callback_faclatam(
            db_name,
            document_id,
            response_data,
            "consulta eventos",
        )
    return None, respuesta_final


def _callback_exito_rama_envio_evento(
    view,
    *,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    document_id: Optional[int],
    company_id: Optional[int],
) -> Tuple[Optional[Response], Any]:
    view._procesar_callback_envio_evento(
        db_name,
        peticion,
        response_data,
        sqs_message_id,
        document_id,
        company_id,
    )
    respuesta_final = peticion.respuesta
    resp_evento_fallido = _respuesta_si_envio_evento_rechazado_en_callback(
        peticion,
        db_name,
        company_id,
        respuesta_final,
        response_data,
        sqs_message_id,
    )
    if resp_evento_fallido is not None:
        return resp_evento_fallido, respuesta_final
    if document_id is not None:
        _persistir_xml_documento_callback_faclatam(
            db_name,
            document_id,
            response_data,
            "evento",
        )
    return None, respuesta_final


def _callback_exito_rama_con_documento(
    view,
    *,
    db_name: str,
    endpoint: str,
    response_data: dict,
    sqs_message_id: str,
    document_id: int,
    company_id: Optional[int],
    respuesta_final: Any,
) -> Tuple[Optional[Response], Any]:
    if endpoint.lower() in ENDPOINTS_CALLBACK_SIN_RESPUESTA_DIAN:
        logger.info(
            "[CALLBACK] Callback %s omitido para actualizar DocumentoElectronico "
            "(sin respuesta DIAN) - document_id=%s",
            endpoint,
            document_id,
        )
        return None, respuesta_final
    logger.info(
        "[CALLBACK] Procesando callback con documento - document_id=%s",
        document_id,
    )
    view._update_documento_electronico(
        db_name, document_id, response_data, sqs_message_id, company_id
    )
    return None, respuesta_final


def _callback_exito_consulta_tercero_sin_documento(
    view,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    company_id: Optional[int],
    respuesta_final: Any,
) -> Tuple[Optional[Response], Any]:
    view._procesar_callback_consulta_datos_tercero(
        db_name, peticion, response_data, sqs_message_id, company_id
    )
    return None, peticion.respuesta


def _callback_exito_resolucion_sin_documento(
    view,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    endpoint: str,
    respuesta_final: Any,
) -> Tuple[Optional[Response], Any]:
    if endpoint == ENDPOINT_NUMBERING_RANGE:
        return None, respuesta_final
    resp = view._procesar_callback_resolucion(
        db_name, peticion, response_data, sqs_message_id
    )
    if resp is not None:
        return resp, respuesta_final
    return None, respuesta_final


def _callback_exito_rama_sin_document_id(
    view,
    *,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    company_id: Optional[int],
    endpoint: str,
    respuesta_final: Any,
) -> Tuple[Optional[Response], Any]:
    from ewoa.inventory.views.faclatam_nomina_callback import (
        procesar_nel_callback_si_aplica,
    )

    nel_out = procesar_nel_callback_si_aplica(
        db_name=db_name,
        peticion=peticion,
        response_data=response_data,
        respuesta_final=respuesta_final,
    )
    if nel_out is not None:
        return nel_out
    payload = peticion.payload or {}
    contexto = payload.get("contexto_callback")
    logger.info(
        "[CALLBACK] document_id es None, contexto_callback=%s",
        contexto,
    )
    if not contexto:
        logger.info(
            "[CALLBACK] No hay contexto_callback en el payload - payload=%s",
            payload,
        )
        return None, respuesta_final
    if contexto == "consulta_datos_tercero":
        return _callback_exito_consulta_tercero_sin_documento(
            view,
            db_name,
            peticion,
            response_data,
            sqs_message_id,
            company_id,
            respuesta_final,
        )
    return _callback_exito_resolucion_sin_documento(
        view,
        db_name,
        peticion,
        response_data,
        sqs_message_id,
        endpoint,
        respuesta_final,
    )


def _dispatch_callback_exito_por_endpoint_faclatam(
    view,
    *,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    document_id: Optional[int],
    company_id: Optional[int],
    endpoint: str,
    respuesta_final: Any,
) -> Tuple[Optional[Response], Any]:
    if endpoint == ENDPOINT_NUMBERING_RANGE and document_id is None:
        return _callback_exito_rama_numbering_range(
            view,
            db_name=db_name,
            peticion=peticion,
            response_data=response_data,
            sqs_message_id=sqs_message_id,
            respuesta_final=respuesta_final,
        )
    if endpoint.startswith("status/events-document/"):
        return _callback_exito_rama_consulta_eventos_cufe(
            view,
            db_name=db_name,
            peticion=peticion,
            response_data=response_data,
            sqs_message_id=sqs_message_id,
            document_id=document_id,
            company_id=company_id,
        )
    if endpoint in ("send-event-data", "send-event"):
        return _callback_exito_rama_envio_evento(
            view,
            db_name=db_name,
            peticion=peticion,
            response_data=response_data,
            sqs_message_id=sqs_message_id,
            document_id=document_id,
            company_id=company_id,
        )
    if document_id is not None:
        return _callback_exito_rama_con_documento(
            view,
            db_name=db_name,
            endpoint=endpoint,
            response_data=response_data,
            sqs_message_id=sqs_message_id,
            document_id=document_id,
            company_id=company_id,
            respuesta_final=respuesta_final,
        )
    return _callback_exito_rama_sin_document_id(
        view,
        db_name=db_name,
        peticion=peticion,
        response_data=response_data,
        sqs_message_id=sqs_message_id,
        company_id=company_id,
        endpoint=endpoint,
        respuesta_final=respuesta_final,
    )


def _procesar_callback_exito_por_endpoint_faclatam(
    view,
    *,
    db_name: str,
    peticion: FaclatamPeticion,
    response_data: dict,
    sqs_message_id: str,
    document_id: Optional[int],
    company_id: Optional[int],
    endpoint: str,
) -> Tuple[Optional[Response], Any]:
    respuesta_final = response_data
    logger.info(
        "[CALLBACK] Procesando callback - endpoint=%s document_id=%s",
        endpoint,
        document_id,
    )
    return _dispatch_callback_exito_por_endpoint_faclatam(
        view,
        db_name=db_name,
        peticion=peticion,
        response_data=response_data,
        sqs_message_id=sqs_message_id,
        document_id=document_id,
        company_id=company_id,
        endpoint=endpoint,
        respuesta_final=respuesta_final,
    )


def _callback_exito_aplica_setup_config_faclatam(
    document_id: Optional[int], endpoint: str
) -> bool:
    if document_id is not None:
        return False
    if not endpoint.startswith("config/"):
        return False
    return "resolution" not in endpoint.lower()


def _aplicar_config_empresa_exito_callback_faclatam(
    view,
    *,
    document_id: Optional[int],
    endpoint: str,
    company_id: Optional[int],
    response_data: dict,
    db_name: str,
    peticion: FaclatamPeticion,
) -> None:
    if not _callback_exito_aplica_setup_config_faclatam(document_id, endpoint):
        return
    if es_endpoint_config_empresa_faclatam(endpoint):
        view._guardar_token_faclatam_empresa_si_exito(
            company_id, response_data, db_name
        )
    procesar_setup_faclatam_siguiente(peticion, company_id=company_id)


def _aplicar_regla_90_a_respuesta_procesada_callback(
    respuesta_procesada: dict, response_data: dict
) -> bool:
    regla_90_ya_validado = es_dian_regla_90_documento_ya_validado(response_data)
    if not regla_90_ya_validado:
        return False
    respuesta_procesada["is_valid"] = True
    respuesta_procesada["response_resultado"] = "Procesado"
    nota = "Documento ya procesado por la DIAN (Regla 90). " "Se conserva como enviado."
    mensaje_previo = respuesta_procesada.get("response_mensaje") or ""
    respuesta_procesada["response_mensaje"] = (
        f"{mensaje_previo}\n{nota}".strip() if mensaje_previo else nota
    )
    return True


def _es_mensaje_duplicado_idempotente_faclatam(response_data: dict) -> bool:
    if not isinstance(response_data, dict):
        return False
    msg_lower = (response_data.get("message") or "").strip().lower()
    return ("ya fue enviado" in msg_lower and "anterior" in msg_lower) or (
        "se registra en la base de datos" in msg_lower
    )


def _estado_envio_doc_electronico_desde_validacion_dian(
    is_valid: bool,
    status_code: Any,
    regla_90_ya_validado: bool,
) -> int:
    if (is_valid and status_code == "00") or regla_90_ya_validado:
        return EstadoEnvioChoices.ENVIADO
    if not is_valid or (status_code and status_code != "00"):
        return EstadoEnvioChoices.ERROR
    return EstadoEnvioChoices.ENVIANDO


def _resolver_estado_envio_doc_electronico_callback(
    response_data: dict,
    respuesta_procesada: dict,
    regla_90_ya_validado: bool,
) -> Optional[int]:
    if _es_mensaje_duplicado_idempotente_faclatam(response_data):
        return EstadoEnvioChoices.ENVIADO
    if not _callback_tiene_respuesta_dian(response_data, respuesta_procesada):
        return None
    is_valid = respuesta_procesada.get("is_valid", False)
    status_code = respuesta_procesada.get("status_code")
    return _estado_envio_doc_electronico_desde_validacion_dian(
        is_valid, status_code, regla_90_ya_validado
    )


def _append_updates_cufe_y_fechas_doc_electronico_callback(
    respuesta_procesada: dict,
    updates: list,
    params: list,
) -> Tuple[Optional[str], bool]:
    cufe = respuesta_procesada.get("cufe")
    if cufe:
        updates.append("cufe = %s")
        params.append(cufe)
    is_valid = respuesta_procesada.get("is_valid", False)
    fecha_hora_aceptacion = respuesta_procesada.get("fecha_hora_aceptacion")
    updates.append("fecha_hora_envio = COALESCE(fecha_hora_envio, NOW())")
    if fecha_hora_aceptacion:
        updates.append("fecha_hora_aceptacion = %s")
        params.append(fecha_hora_aceptacion)
    return cufe, is_valid


def _append_updates_estado_envio_doc_electronico_callback(
    response_data: dict,
    respuesta_procesada: dict,
    regla_90_ya_validado: bool,
    document_id: int,
    updates: list,
    params: list,
) -> Optional[int]:
    estado_envio = _resolver_estado_envio_doc_electronico_callback(
        response_data, respuesta_procesada, regla_90_ya_validado
    )
    if estado_envio is None:
        logger.info(
            "[CALLBACK] Sin respuesta DIAN: se omite actualización de estado_envio "
            "para document_id=%s",
            document_id,
        )
        return None
    updates.append("estado_envio = %s")
    params.append(estado_envio)
    return estado_envio


def _callback_tiene_respuesta_dian(
    response_data: dict, respuesta_procesada: dict
) -> bool:
    is_valid = respuesta_procesada.get("is_valid", False)
    status_code = respuesta_procesada.get("status_code")
    return bool(
        status_code is not None
        or is_valid
        or (isinstance(response_data, dict) and response_data.get("ResponseDian"))
    )


def _respuesta_dian_fallback_update_doc_electronico_callback(
    response_data: dict,
) -> dict:
    from ewoa.inventory.services.documento_electronico_services import (
        DocumentoElectronicoService,
    )

    return {
        "cufe": DocumentoElectronicoService._extraer_cufe_o_cude_respuesta_faclatam(
            response_data
        ),
        "is_valid": False,
        "status_code": None,
        "response_resultado": response_data.get("resultado")
        or response_data.get("Resultado"),
        "response_mensaje": response_data.get("mensaje")
        or response_data.get("Mensaje"),
        "response_object": response_data,
    }


def _procesar_respuesta_dian_update_doc_electronico_callback(
    response_data: dict,
    document_id: int,
    sqs_message_id: str,
) -> dict:
    from ewoa.inventory.constants.documento_electronico_constants import (
        TipoRespuestaDianChoices,
    )
    from ewoa.inventory.services.documento_electronico_services import (
        DocumentoElectronicoService,
    )

    try:
        logger.info(
            "[CALLBACK] Procesando respuesta DIAN con procesar_respuesta_dian - "
            "document_id=%s, sqs_message_id=%s",
            document_id,
            sqs_message_id,
        )
        respuesta_procesada = DocumentoElectronicoService.procesar_respuesta_dian(
            respuesta_dian=response_data,
            tipo_respuesta=TipoRespuestaDianChoices.FACTURA,
        )
        logger.info(
            "[CALLBACK] Respuesta procesada - is_valid=%s, status_code=%s, cufe=%s",
            respuesta_procesada.get("is_valid"),
            respuesta_procesada.get("status_code"),
            respuesta_procesada.get("cufe"),
        )
        return respuesta_procesada
    except Exception as e:
        logger.error(
            "[CALLBACK] Error al procesar respuesta DIAN: %s",
            str(e),
            exc_info=True,
        )
        return _respuesta_dian_fallback_update_doc_electronico_callback(response_data)


def _lineas_mensaje_respuesta_dian_doc_electronico_callback(
    respuesta_procesada: dict,
) -> list:
    mensajes = []
    status_message = respuesta_procesada.get("status_message")
    if status_message:
        mensajes.append(str(status_message))

    response_mensaje = respuesta_procesada.get("response_mensaje")
    if response_mensaje:
        mensajes.append(str(response_mensaje))

    errores_generales = respuesta_procesada.get("errores_generales", [])
    if errores_generales:
        errores_str = ", ".join(
            [err.get("descripcion", str(err)) for err in errores_generales[:5]]
        )
        if errores_str:
            mensajes.append(f"Errores: {errores_str}")
    return mensajes


def _append_updates_campos_respuesta_dian_doc_electronico_callback(
    respuesta_procesada: dict,
    response_data: dict,
    tiene_respuesta_dian: bool,
    updates: list,
    params: list,
) -> None:
    if not tiene_respuesta_dian:
        return
    status_code = respuesta_procesada.get("status_code")
    if status_code:
        updates.append("response_respuesta = %s")
        params.append(str(status_code)[:20])

    response_resultado = respuesta_procesada.get("response_resultado")
    if response_resultado:
        updates.append("response_resultado = %s")
        params.append(str(response_resultado)[:50])

    mensajes = _lineas_mensaje_respuesta_dian_doc_electronico_callback(
        respuesta_procesada
    )
    if mensajes:
        updates.append("response_mensaje = %s")
        params.append("\n".join(mensajes))

    updates.append("response_fecha_hora = %s")
    params.append(timezone.now())

    consecutivo_documento = respuesta_procesada.get("prefijo_numero_documento")
    if consecutivo_documento:
        updates.append("consecutivo_documento = %s")
        params.append(consecutivo_documento)

    response_object = respuesta_procesada.get("response_object", response_data)
    updates.append("response_object = %s")
    params.append(json.dumps(response_object))


def _documento_xml_para_update_callback(
    respuesta_procesada: dict, response_data: dict
) -> Optional[str]:
    from ewoa.inventory.services.documento_electronico_services import (
        DocumentoElectronicoService,
    )

    documento_xml = respuesta_procesada.get("documento_xml")
    if documento_xml:
        return documento_xml
    if not isinstance(response_data, dict):
        return None
    return DocumentoElectronicoService.extraer_documento_xml_de_respuesta_faclatam(
        response_data
    )


def _append_update_documento_xml_callback_si_corresponde(
    cursor,
    doc_electronico_id: int,
    respuesta_procesada: dict,
    response_data: dict,
    updates: list,
    params: list,
) -> None:
    from ewoa.inventory.services.documento_electronico_services import (
        DocumentoElectronicoService,
    )

    documento_xml = _documento_xml_para_update_callback(
        respuesta_procesada, response_data
    )
    if not documento_xml:
        return
    cursor.execute(
        "SELECT documento_xml FROM inm_documento_electronico WHERE id = %s",
        [doc_electronico_id],
    )
    row = cursor.fetchone()
    xml_actual = row[0] if row else None
    if DocumentoElectronicoService._debe_reemplazar_documento_xml(
        xml_actual, documento_xml
    ):
        updates.append("documento_xml = %s")
        params.append(documento_xml)


def _mensaje_legible_dict_error_faclatam(
    data: dict, fallback_mensaje: str
) -> tuple[str, dict]:
    message = data.get("message") or fallback_mensaje
    errors = data.get("errors")
    if not (isinstance(errors, dict) and errors):
        return message, data
    parts = [message]
    for field, msgs in errors.items():
        if isinstance(msgs, list):
            parts.append(f"{field}: {'; '.join(str(m) for m in msgs)}")
        else:
            parts.append(f"{field}: {msgs}")
    return " | ".join(parts), data


def _parse_error_mensaje_faclatam_desde_body(
    raw: str,
) -> Optional[tuple[str, dict]]:
    body_marker = "| Body:"
    if body_marker not in raw:
        return None
    try:
        json_part = raw.split(body_marker, 1)[1].strip()
        data = json.loads(json_part)
        if isinstance(data, dict):
            return _mensaje_legible_dict_error_faclatam(data, raw)
    except (json.JSONDecodeError, TypeError, IndexError):
        pass
    return None


def _parse_error_mensaje_faclatam_desde_json(
    raw: str,
) -> Optional[tuple[str, dict]]:
    try:
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("message"):
            return _mensaje_legible_dict_error_faclatam(data, data.get("message", ""))
    except (json.JSONDecodeError, TypeError):
        pass
    return None


def _prefix_y_numero_correo_faclatam_callback(
    documento_electronico, documento
) -> tuple[str, str]:
    consecutivo = (documento_electronico.consecutivo_documento or "").strip()
    match = re.match(r"^(\D*)(\d+)$", consecutivo)
    if match:
        return match.group(1) or "", match.group(2)
    return consecutivo, str(documento.numero_documento)


def _tercero_email_facturacion_electronica_callback(db_name: str, documento):
    if not documento.tercero:
        return None
    qs = TerceroEmail.objects.using(db_name).filter(
        tercero=documento.tercero,
        envio_factura_electronica=True,
    )
    if not qs.exists():
        return None
    return qs.first()


def _pdf_base64_documento_faclatam_callback(document_id: int) -> str:
    from django.test import RequestFactory

    factory = RequestFactory()
    mock_request = factory.post("/")
    mock_request.user = None
    pdf_bytes, _ = DocumentoImpresionService.obtener_pdf_bytes(
        documento_id=int(document_id),
        request=mock_request,
    )
    return base64.b64encode(pdf_bytes).decode("ascii")


def _payload_send_email_tras_cufe_faclatam(
    tercero_email, prefix: str, number: str, base64_pdf: str
) -> dict:
    return {
        "alternate_email": str(tercero_email.email).strip(),
        "number": str(number),
        "prefix": prefix,
        "base64graphicrepresentation": base64_pdf,
    }


def _enviar_correo_send_email_tras_cufe_callback(
    *,
    db_name: str,
    document_id: int,
    company_id: Optional[int],
    tercero_email,
    prefix: str,
    number: str,
) -> None:
    set_current_db_name(db_name)
    try:
        base64_pdf = _pdf_base64_documento_faclatam_callback(document_id)
        payload = _payload_send_email_tras_cufe_faclatam(
            tercero_email, prefix, number, base64_pdf
        )
        resolved_company_id = _resolver_company_id_callback_desde_db(
            company_id, db_name
        )
        service = FaclatamService()
        result = service.enviar_peticion(
            documento_id=int(document_id),
            payload=payload,
            endpoint="send-email",
            user=None,
            company_id=resolved_company_id,
            using_db=db_name,
        )
        logger.info(
            "[CALLBACK] Correo enviado automáticamente después de actualizar CUFE - "
            "document_id=%s, email=%s, result=%s",
            document_id,
            tercero_email.email,
            result,
        )
    except Exception as e:
        logger.error(
            "[CALLBACK] Error al enviar correo automático después de actualizar "
            "CUFE - document_id=%s, error=%s",
            document_id,
            str(e),
            exc_info=True,
        )
    finally:
        clear_current_db_name()


def _resolver_company_id_callback_desde_db(
    company_id: Optional[int], db_name: str
) -> Optional[int]:
    if company_id is not None:
        return company_id
    if not db_name.startswith("empresa_"):
        return None
    try:
        return int(db_name.split("_", 1)[1])
    except (ValueError, IndexError):
        return None


def _contexto_correo_automatico_cufe_callback(
    db_name: str, document_id: int
) -> Optional[Tuple[Any, Any, Any]]:
    documento = Documento.objects.using(db_name).filter(id=document_id).first()
    documento_electronico = (
        DocumentoElectronico.objects.using(db_name)
        .filter(documento_id=document_id)
        .first()
    )
    if not (documento and documento_electronico and documento.tercero):
        logger.warning(
            "[CALLBACK] No se puede enviar correo automático - documento, "
            "documento_electronico o tercero no encontrado - document_id=%s",
            document_id,
        )
        return None
    tercero_email = _tercero_email_facturacion_electronica_callback(db_name, documento)
    if tercero_email is None:
        logger.info(
            "[CALLBACK] No se envía correo automático - tercero sin email "
            "configurado para envío de factura electrónica - document_id=%s, "
            "tercero_id=%s",
            document_id,
            documento.tercero_id,
        )
        return None
    return documento, documento_electronico, tercero_email


def _intentar_envio_correo_automatico_tras_cufe_callback(
    *,
    db_name: str,
    document_id: int,
    company_id: Optional[int],
) -> None:
    try:
        contexto = _contexto_correo_automatico_cufe_callback(db_name, document_id)
        if contexto is None:
            return
        documento, documento_electronico_actualizado, tercero_email = contexto

        prefix, number = _prefix_y_numero_correo_faclatam_callback(
            documento_electronico_actualizado, documento
        )
        _enviar_correo_send_email_tras_cufe_callback(
            db_name=db_name,
            document_id=document_id,
            company_id=company_id,
            tercero_email=tercero_email,
            prefix=prefix,
            number=number,
        )
    except Exception as e:
        logger.error(
            "[CALLBACK] Error al procesar envío automático de correo después de "
            "actualizar CUFE - document_id=%s, error=%s",
            document_id,
            str(e),
            exc_info=True,
        )


def _marcar_peticion_callback_error_si_company(
    company_id: Optional[int],
    sqs_message_id: str,
    mensaje: str,
) -> None:
    if not company_id:
        return
    try:
        db_name = CompanyDbResolver.resolve_company_db(company_id)
        peticion = FaclatamPeticion.objects.using(db_name).get(
            sqs_message_id=sqs_message_id
        )
        peticion.marcar_como_error(mensaje)
    except Exception:
        pass


def _response_data_callback_rama_error_faclatam(request) -> dict:
    data = request.data.get("response") or request.data.get("respuesta") or {}
    return data if isinstance(data, dict) else {}


def _sincronizar_envio_evento_callback_rama_error(
    view,
    *,
    endpoint_peticion: str,
    db_name: str,
    peticion: FaclatamPeticion,
    request,
    sqs_message_id: str,
    document_id: Optional[int],
    company_id: Optional[int],
) -> None:
    if not _es_endpoint_envio_evento(endpoint_peticion):
        return
    try:
        view._procesar_callback_envio_evento(
            db_name,
            peticion,
            _response_data_callback_rama_error_faclatam(request),
            sqs_message_id,
            document_id,
            company_id,
        )
    except Exception as proc_err:
        logger.warning(
            "[CALLBACK] Error al sincronizar log de evento en rama ERROR: %s",
            proc_err,
            exc_info=True,
        )


def _reintentar_pruebas_habilitacion_callback_error(
    peticion: FaclatamPeticion,
    callback_estado: str,
    request,
    company_id: Optional[int],
) -> None:
    if not debe_reintentar_pruebas_habilitacion(
        peticion, callback_estado, request.data.get("response") or {}
    ):
        return
    procesar_error_pruebas_habilitacion(
        company_id,
        endpoint=(peticion.endpoint or "").strip() or None,
    )


def _finalizar_callback_faclatam_error_o_timeout(
    view,
    *,
    callback_estado: str,
    request,
    raw_error: str,
    mensaje_legible: str,
    error_parseado: dict,
    response_data_callback: Any,
    mensaje_dian: Any,
    peticion: FaclatamPeticion,
    db_name: str,
    document_id: Optional[int],
    endpoint_peticion: str,
    company_id: Optional[int],
    sqs_message_id: str,
    parse_error_fn: Callable[[str], tuple[str, dict]],
) -> Response:
    raw_error, mensaje_legible, error_parseado = (
        _ajustar_errores_callback_estado_error_o_timeout(
            callback_estado,
            request,
            raw_error,
            mensaje_legible,
            error_parseado,
            response_data_callback,
            mensaje_dian,
            parse_error_fn,
        )
    )
    _guardar_peticion_callback_estado_error_o_timeout(
        peticion,
        db_name,
        callback_estado,
        mensaje_legible,
        raw_error,
        error_parseado,
        request,
        sqs_message_id,
    )
    _marcar_documento_electronico_error_callback_si_aplica(
        db_name, document_id, endpoint_peticion
    )
    _sincronizar_envio_evento_callback_rama_error(
        view,
        endpoint_peticion=endpoint_peticion,
        db_name=db_name,
        peticion=peticion,
        request=request,
        sqs_message_id=sqs_message_id,
        document_id=document_id,
        company_id=company_id,
    )
    _notificar_empresa_callback_error_o_timeout(
        company_id,
        callback_estado,
        endpoint_peticion,
        mensaje_legible,
        raw_error,
        mensaje_dian,
        document_id,
        db_name,
    )
    _reintentar_pruebas_habilitacion_callback_error(
        peticion, callback_estado, request, company_id
    )
    return _response_callback_faclatam_200(
        sqs_message_id, "Callback procesado (estado error/timeout)"
    )


def _eventos_response_consulta_cufe_faclatam(response_data: dict) -> list:
    eventos_response = response_data.get("events", [])
    inner = response_data.get("response")
    if not eventos_response and isinstance(inner, dict):
        eventos_response = inner.get("events", [])
    return eventos_response


def _normalizar_respuesta_consulta_eventos_cufe_callback(
    response_data: dict,
) -> Tuple[dict, list]:
    inner = response_data.get("response")
    eventos_response = _eventos_response_consulta_cufe_faclatam(response_data)
    respuesta_normalizada = {
        "success": response_data.get("success") or (inner or {}).get("success", False),
        "message": response_data.get("message") or (inner or {}).get("message", ""),
        "events": eventos_response,
    }
    if "ResponseDian" in response_data or (
        isinstance(inner, dict) and "ResponseDian" in inner
    ):
        respuesta_normalizada["ResponseDian"] = response_data.get("ResponseDian") or (
            inner or {}
        ).get("ResponseDian")
    return respuesta_normalizada, eventos_response


def _company_id_desde_peticion_callback(peticion) -> Optional[int]:
    payload = peticion.payload or {}
    if isinstance(payload, dict) and payload.get("company_id"):
        return payload.get("company_id")
    if getattr(peticion, "company_id", None):
        company_id = peticion.company_id
        logger.info(
            "[CALLBACK] Obtenido company_id desde peticion.company_id: %s",
            company_id,
        )
        return company_id
    return None


def _company_id_desde_documento_callback(
    db_name: str, document_id: int
) -> Optional[int]:
    try:
        documento = Documento.objects.using(db_name).get(id=document_id)
        if getattr(documento, "empresa", None):
            company_id = documento.empresa.id
            logger.info(
                "[CALLBACK] Obtenido company_id desde documento.empresa.id: %s",
                company_id,
            )
            return company_id
    except Exception as e:
        logger.warning(
            "[CALLBACK] Error al obtener company_id desde documento: %s",
            str(e),
        )
    return None


def _resolver_company_id_peticion_callback_faclatam(
    company_id: Optional[int],
    peticion,
    document_id: Optional[int],
    db_name: str,
) -> Optional[int]:
    if company_id:
        return company_id
    company_id = _company_id_desde_peticion_callback(peticion)
    if company_id:
        return company_id
    if document_id:
        return _company_id_desde_documento_callback(db_name, document_id)
    return None


def _status_description_get_status_event_dian(respuesta_normalizada: dict) -> str:
    try:
        response_dian = respuesta_normalizada.get("ResponseDian") or {}
        body = (response_dian.get("Envelope") or {}).get("Body") or {}
        get_status = body.get("GetStatusEventResponse") or {}
        result = get_status.get("GetStatusEventResult") or {}
        if isinstance(result, dict):
            return (result.get("StatusDescription") or "").strip()
    except (AttributeError, TypeError):
        pass
    return ""


def _notificacion_eventos_cufe_error_o_vacio(
    success: bool,
    total_eventos: int,
    status_description: str,
    message_response: str,
) -> Optional[Tuple[str, str, str]]:
    if not success:
        return (
            "error",
            "Error en consulta de eventos",
            status_description
            or message_response
            or "Error al consultar eventos del documento",
        )
    if total_eventos == 0:
        return (
            "info",
            "Consulta de eventos completada",
            message_response
            or "No se encontraron eventos registrados para este documento",
        )
    return None


def _mensaje_notificacion_eventos_cufe_con_datos(
    total_eventos: int,
    document_id: Optional[int],
    eventos_registrados_count: int,
) -> str:
    if document_id and eventos_registrados_count > 0:
        return (
            f"Se encontraron {total_eventos} evento(s) para el documento. "
            f"{eventos_registrados_count} evento(s) nuevo(s) registrado(s) "
            "en el sistema."
        )
    if document_id:
        return (
            f"Se encontraron {total_eventos} evento(s) para el documento. "
            "Todos los eventos ya estaban registrados."
        )
    return f"Se encontraron {total_eventos} evento(s) para el documento."


def _nivel_titulo_mensaje_notificacion_eventos_cufe(
    respuesta_normalizada: dict,
    eventos_response: list,
    document_id: Optional[int],
    eventos_registrados_count: int,
) -> Tuple[str, str, str]:
    total_eventos = len(eventos_response)
    success = respuesta_normalizada.get("success", False)
    message_response = respuesta_normalizada.get("message", "")
    status_description = _status_description_get_status_event_dian(
        respuesta_normalizada
    )

    temprano = _notificacion_eventos_cufe_error_o_vacio(
        success, total_eventos, status_description, message_response
    )
    if temprano is not None:
        return temprano

    mensaje = _mensaje_notificacion_eventos_cufe_con_datos(
        total_eventos, document_id, eventos_registrados_count
    )
    return ("success", "Eventos consultados exitosamente", mensaje)


def _mensaje_rechazo_dian_envio_evento(
    dian_evento: dict, mensaje_dian_evento: str
) -> str:
    if mensaje_dian_evento:
        return mensaje_dian_evento
    if dian_evento.get("status_description"):
        return dian_evento.get("status_description")
    return dian_evento.get("status_message") or ""


def _aplicar_rechazo_dian_envio_evento_si_corresponde(
    success: bool,
    message: str,
    dian_evento: Optional[dict],
    mensaje_dian_evento: str,
    peticion_id: int,
    event_id: Any,
) -> Tuple[bool, str]:
    if dian_evento is None or dian_evento.get("autorizada"):
        return success, message
    logger.info(
        "[CALLBACK] Evento rechazado por DIAN (IsValid/StatusCode) - "
        "peticion_id=%s event_id=%s status_code=%s",
        peticion_id,
        event_id,
        dian_evento.get("status_code"),
    )
    return False, _mensaje_rechazo_dian_envio_evento(dian_evento, mensaje_dian_evento)


def _aplicar_tacita_o_exito_dian_envio_evento(
    success: bool,
    message: str,
    cude: Optional[str],
    rechazo_plazo_tacita: bool,
    dian_evento: Optional[dict],
    peticion_id: int,
    event_id: Any,
) -> Tuple[bool, str, Optional[str], bool]:
    if rechazo_plazo_tacita:
        logger.info(
            "[CALLBACK] Rechazo por plazo de aceptación tácita - "
            "peticion_id=%s event_id=%s",
            peticion_id,
            event_id,
        )
        return False, mensaje_usuario_plazo_aceptacion_tacita(), cude, False
    if success or not dian_evento or not dian_evento.get("autorizada"):
        return success, message, cude, False
    logger.info(
        "[CALLBACK] Evento tratado como éxito por IsValid/StatusCode DIAN "
        "aunque Faclatam success=false - peticion_id=%s event_id=%s",
        peticion_id,
        event_id,
    )
    nuevo_cude = cude or dian_evento.get("xml_document_key") or cude
    nuevo_msg = (
        dian_evento.get("status_message")
        or dian_evento.get("status_description")
        or message
    )
    return True, nuevo_msg, nuevo_cude, True


def _extraer_contexto_dian_envio_evento_faclatam(
    inner_response: dict, message: str
) -> Tuple[dict, Any, str, list]:
    payload = (
        inner_response if isinstance(inner_response, dict) else {"message": message}
    )
    dian_evento = extraer_resultado_send_event_dian(payload)
    mensaje_dian_evento, lista_dian_evento = extraer_mensajes_error_send_event(payload)
    return payload, dian_evento, mensaje_dian_evento, lista_dian_evento


def _rechazo_plazo_tacita_envio_evento_callback(
    message: str,
    inner_response: dict,
    response_data: dict,
    dian_evento: Any,
    mensaje_dian_evento: str,
    lista_dian_evento: list,
) -> bool:
    return es_error_plazo_aceptacion_tacita(
        message,
        inner_response,
        response_data,
        dian_evento,
        mensaje_dian_evento,
        *lista_dian_evento,
    )


def _resolver_success_envio_evento_callback_faclatam(
    inner_response: dict,
    response_data: dict,
    *,
    success: bool,
    message: str,
    cude: Optional[str],
    peticion_id: int,
    event_id: Any,
) -> dict:
    _payload, dian_evento, mensaje_dian_evento, lista_dian_evento = (
        _extraer_contexto_dian_envio_evento_faclatam(inner_response, message)
    )
    rechazo_plazo_tacita = _rechazo_plazo_tacita_envio_evento_callback(
        message,
        inner_response,
        response_data,
        dian_evento,
        mensaje_dian_evento,
        lista_dian_evento,
    )
    success, message = _aplicar_rechazo_dian_envio_evento_si_corresponde(
        success, message, dian_evento, mensaje_dian_evento, peticion_id, event_id
    )
    success, message, cude, dian_autorizada_pese_a_faclatam = (
        _aplicar_tacita_o_exito_dian_envio_evento(
            success,
            message,
            cude,
            rechazo_plazo_tacita,
            dian_evento,
            peticion_id,
            event_id,
        )
    )
    return {
        "success": success,
        "message": message,
        "cude": cude,
        "dian_autorizada_pese_a_faclatam": dian_autorizada_pese_a_faclatam,
        "dian_evento": dian_evento,
        "rechazo_plazo_tacita": rechazo_plazo_tacita,
    }


def _guardar_error_consulta_tercero_callback(
    db_name: str, peticion, datos_tercero: dict, error: Exception
) -> None:
    logger.error(
        "[CALLBACK] Error al procesar callback de consulta de datos de tercero: %s",
        str(error),
        exc_info=True,
    )
    datos_tercero["mensaje"] = f"Error al procesar respuesta: {str(error)}"
    peticion.respuesta = {
        "success": False,
        "datos_tercero": datos_tercero,
        "error": str(error),
    }
    peticion.save(using=db_name, update_fields=["respuesta", "updated_at"])


def _plantilla_datos_tercero_integracion_callback(payload: dict) -> dict:
    nit = payload.get("nit", "")
    return {
        "primer_nombre": "",
        "segundo_nombre": "",
        "primer_apellido": "",
        "segundo_apellido": "",
        "descripcion": "",
        "email": "",
        "sexo": "",
        "mensaje": "",
        "nit": nit,
        "tipo_documento_id": payload.get("tipo_documento_id"),
    }


def _acquirer_result_consulta_tercero_faclatam(response_data: dict) -> dict:
    response_dian = response_data.get("ResponseDian", {})
    return response_dian.get("GetAcquirerResponse", {}).get("GetAcquirerResult", {})


def _aplicar_nombre_tercero_por_tipo_identificacion(
    db_name: str,
    datos_tercero: dict,
    tipo_documento_id: Any,
    nombre_completo: str,
    separar_nombres_fn: Callable[[str], tuple],
) -> None:
    from ewoa.common.models.tercero import TipoDeIdentificacion

    try:
        tipo_identificacion = TipoDeIdentificacion.objects.using(db_name).get(
            id=tipo_documento_id
        )
        if tipo_identificacion.requiere_nombre_completo:
            partes = separar_nombres_fn(nombre_completo or "")
            if not partes:
                partes = ("", "", "", "")
            n1, n2, a1, a2 = partes
            datos_tercero["primer_nombre"] = n1
            datos_tercero["segundo_nombre"] = n2
            datos_tercero["primer_apellido"] = a1
            datos_tercero["segundo_apellido"] = a2
        else:
            datos_tercero["descripcion"] = nombre_completo
    except TipoDeIdentificacion.DoesNotExist:
        logger.warning(
            "[CALLBACK] Tipo de identificación %s no encontrado",
            tipo_documento_id,
        )
        datos_tercero["descripcion"] = nombre_completo


def _rellenar_datos_tercero_desde_response_faclatam(
    db_name: str,
    response_data: dict,
    datos_tercero: dict,
    tipo_documento_id: Any,
    separar_nombres_fn: Callable[[str], tuple],
) -> bool:
    success = response_data.get("success", False)
    if not success:
        datos_tercero["mensaje"] = response_data.get(
            "message", "Error al consultar datos del tercero"
        )
        return False

    acquirer_result = _acquirer_result_consulta_tercero_faclatam(response_data)
    nombre_completo = acquirer_result.get("ReceiverName", "")
    datos_tercero["email"] = acquirer_result.get("ReceiverEmail", "")

    if not tipo_documento_id:
        datos_tercero["descripcion"] = nombre_completo
        return True

    _aplicar_nombre_tercero_por_tipo_identificacion(
        db_name,
        datos_tercero,
        tipo_documento_id,
        nombre_completo,
        separar_nombres_fn,
    )
    return True


def _enviar_websocket_datos_tercero_callback(
    company_id: int,
    peticion: FaclatamPeticion,
    datos_tercero: dict,
    nit: str,
) -> None:
    from asgiref.sync import async_to_sync
    from channels.layers import get_channel_layer

    channel_layer = get_channel_layer()
    if not channel_layer:
        logger.error(
            "[CALLBACK] Channel layer no disponible - no se puede enviar WebSocket"
        )
        return
    grupo = f"empresa_{company_id}"
    async_to_sync(channel_layer.group_send)(
        grupo,
        {
            "type": "datos_tercero",
            "peticion_id": peticion.id,
            "datos": datos_tercero,
        },
    )
    logger.info(
        "[CALLBACK] Datos de tercero enviados por WebSocket - "
        "company_id=%s nit=%s peticion_id=%s",
        company_id,
        nit,
        peticion.id,
    )


def _notificar_consulta_datos_tercero_callback(
    company_id: int,
    peticion: FaclatamPeticion,
    datos_tercero: dict,
    success: bool,
    nit: str,
) -> None:
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_empresa

        nivel = "success" if success else "error"
        titulo = (
            "Datos de tercero consultados"
            if success
            else "Error al consultar datos de tercero"
        )
        mensaje = (
            f"Datos obtenidos para NIT {nit}"
            if success
            else datos_tercero.get("mensaje", "Error desconocido")
        )

        _enviar_websocket_datos_tercero_callback(
            company_id, peticion, datos_tercero, nit
        )

        enviar_notificacion_empresa(
            empresa_id=company_id,
            titulo=titulo,
            mensaje=mensaje,
            nivel=nivel,
        )
    except Exception as e:
        logger.warning(
            "[CALLBACK] Error al enviar datos de tercero por WebSocket: %s",
            str(e),
            exc_info=True,
        )


def _extraer_inner_response_envio_evento_faclatam(response_data: dict) -> dict:
    inner = response_data.get("response")
    if isinstance(inner, dict):
        return inner
    return response_data


def _campos_inner_response_envio_evento_faclatam(inner_response: dict) -> dict:
    return {
        "success": inner_response.get("success", False),
        "message": inner_response.get("message", ""),
        "cude": inner_response.get("cude") or inner_response.get("cude_evento"),
        "date_issue": inner_response.get("date_issue"),
        "seller_id": inner_response.get("seller_id"),
        "seller_name": inner_response.get("seller_name"),
        "invoice_number": inner_response.get("invoice_number"),
        "invoice_cufe": inner_response.get("invoice_cufe"),
    }


def _construir_respuesta_normalizada_envio_evento_faclatam(
    evaluacion: dict,
    *,
    event_id: Any,
    type_rejection_id: Any,
    date_issue: Any,
    seller_id: Any,
    seller_name: Any,
    invoice_number: Any,
    invoice_cufe: Any,
) -> dict:
    dian_evento = evaluacion.get("dian_evento")
    respuesta_normalizada = {
        "success": evaluacion["success"],
        "message": evaluacion["message"],
        "cude": evaluacion["cude"],
        "event_id": event_id,
        "type_rejection_id": type_rejection_id,
        "date_issue": date_issue,
        "seller_id": seller_id,
        "seller_name": seller_name,
        "invoice_number": invoice_number,
        "invoice_cufe": invoice_cufe,
    }
    if evaluacion.get("dian_autorizada_pese_a_faclatam"):
        respuesta_normalizada["dian_autorizada_pese_a_faclatam"] = True
        if dian_evento:
            respuesta_normalizada["status_code"] = dian_evento.get("status_code")
            respuesta_normalizada["status_message"] = dian_evento.get("status_message")
    return respuesta_normalizada


def _log_envio_evento_por_peticion_id(logs_qs, peticion_id: int):
    for log in logs_qs.order_by("-fecha_hora"):
        response_recibido = log.response_recibido or {}
        if not isinstance(response_recibido, dict):
            continue
        if response_recibido.get("peticion_id") != peticion_id:
            continue
        logger.info(
            "[CALLBACK] Log encontrado por peticion_id - log_id=%s",
            log.id,
        )
        return log
    return None


def _tipo_evento_dian_int_desde_item_secuencial(item: dict) -> Optional[int]:
    tipo_sig = item.get("tipo")
    if tipo_sig is None:
        return None
    try:
        return int(tipo_sig)
    except (ValueError, TypeError):
        return None


def _nombre_adjunto_xml_evento_dian_faclatam(documento) -> str:
    return f"{documento.prefijo or 'FE'}_" f"{documento.numero_documento or 0}.xml"


def _payload_siguiente_evento_xml_faclatam(
    documento, tipo_sig: int, usar_xml: bool, xml: str
) -> Tuple[dict, str]:
    base64_xml = base64.b64encode(xml.encode("utf-8")).decode("ascii")
    nombre = _nombre_adjunto_xml_evento_dian_faclatam(documento)
    payload = {
        "event_id": tipo_sig,
        "base64_attacheddocument_name": nombre,
        "base64_attacheddocument": base64_xml,
        "sendmail": True,
        "usar_xml_eventos": usar_xml,
    }
    return payload, "send-event"


def _payload_siguiente_evento_cufe_faclatam(
    tipo_sig: int, usar_xml: bool, cufe: str
) -> Tuple[dict, str]:
    payload = {
        "event_id": tipo_sig,
        "document_reference": {"cufe": cufe},
        "usar_xml_eventos": usar_xml,
    }
    return payload, "send-event-data"


def _anadir_rechazo_payload_siguiente_evento_dian(
    next_payload: dict, tipo_sig: int, tipo_rechazo_sig: Any
) -> None:
    from ewoa.inventory.constants.evento_documento_electronico_constants import (
        RECLAMO as RECLAMO_CONST,
    )

    if tipo_sig == RECLAMO_CONST and tipo_rechazo_sig:
        next_payload["type_rejection_id"] = tipo_rechazo_sig


def _buscar_log_evento_envio_callback(
    db_name: str,
    documento,
    documento_electronico,
    event_id: Any,
    peticion_id: int,
):
    from ewoa.inventory.models.evento_documento_electronico import (
        DocumentoElectronicoLogEvento,
    )

    logs_qs = DocumentoElectronicoLogEvento.objects.using(db_name).filter(
        documento=documento,
        documento_electronico=documento_electronico,
        tipo_evento=event_id,
    )
    logger.info(
        "[CALLBACK] Buscando log de evento - peticion_id=%s document_id=%s "
        "tipo_evento=%s total_logs=%s",
        peticion_id,
        documento.id,
        event_id,
        logs_qs.count(),
    )
    log_por_peticion = _log_envio_evento_por_peticion_id(logs_qs, peticion_id)
    if log_por_peticion is not None:
        return log_por_peticion
    return _log_evento_envio_fallback_reciente(
        logs_qs, peticion_id, documento.id, event_id
    )


def _log_evento_envio_fallback_reciente(
    logs_qs, peticion_id: int, document_id: int, event_id: Any
):
    log_evento = logs_qs.order_by("-fecha_hora").first()
    if log_evento:
        logger.info(
            "[CALLBACK] Log encontrado por fecha más reciente - log_id=%s",
            log_evento.id,
        )
        return log_evento
    logger.warning(
        "[CALLBACK] No se encontró ningún log de evento - peticion_id=%s "
        "document_id=%s tipo_evento=%s",
        peticion_id,
        document_id,
        event_id,
    )
    return None


_MAPEO_ESTADO_DIAN_FACLATAM_CALLBACK = {
    "COMPLETADO": EstadoEnvioChoices.ENVIADO,
    "COMPLETO": EstadoEnvioChoices.ENVIADO,
    "ENVIADO": EstadoEnvioChoices.ENVIADO,
    "ACEPTADO": EstadoEnvioChoices.ENVIADO,
    "APROBADO": EstadoEnvioChoices.ENVIADO,
    "ERROR": EstadoEnvioChoices.ERROR,
    "RECHAZADO": EstadoEnvioChoices.ERROR,
    "FALLIDO": EstadoEnvioChoices.ERROR,
    "PENDIENTE": EstadoEnvioChoices.ENVIANDO,
    "PROCESANDO": EstadoEnvioChoices.ENVIANDO,
    "ENVIANDO": EstadoEnvioChoices.ENVIANDO,
}


def _mapear_estado_dian_a_estado_envio_faclatam(estado_dian: str) -> int:
    if not estado_dian:
        return EstadoEnvioChoices.SIN_ENVIAR
    estado_dian_upper = str(estado_dian).upper().strip()
    return _MAPEO_ESTADO_DIAN_FACLATAM_CALLBACK.get(
        estado_dian_upper, EstadoEnvioChoices.ENVIADO
    )


def _formato_duracion_segundos_faclatam(duracion_segundos: float) -> str:
    if duracion_segundos >= 60:
        return f"{int(duracion_segundos // 60)}m {int(duracion_segundos % 60)}s"
    return f"{int(duracion_segundos)}s"


def _duracion_procesamiento_peticion_faclatam(peticion: FaclatamPeticion):
    if not peticion.procesado_at:
        return None
    duracion_segundos = (peticion.procesado_at - peticion.created_at).total_seconds()
    return {
        "segundos": round(duracion_segundos, 2),
        "formato": _formato_duracion_segundos_faclatam(duracion_segundos),
    }


def _item_historial_peticion_faclatam(peticion: FaclatamPeticion) -> dict:
    return {
        "id": peticion.id,
        "documento_id": peticion.documento_id,
        "estado": peticion.estado,
        "endpoint": peticion.endpoint,
        "intentos": peticion.intentos,
        "max_intentos": peticion.max_intentos,
        "error_mensaje": peticion.error_mensaje,
        "respuesta": peticion.respuesta,
        "sqs_message_id": peticion.sqs_message_id,
        "created_at": peticion.created_at.isoformat(),
        "updated_at": peticion.updated_at.isoformat(),
        "procesado_at": (
            peticion.procesado_at.isoformat() if peticion.procesado_at else None
        ),
        "duracion": _duracion_procesamiento_peticion_faclatam(peticion),
        "tiene_respuesta": bool(peticion.respuesta),
        "payload": peticion.payload,
    }


def _db_config_resumen_faclatam(connections, db: str) -> dict:
    if db not in connections.databases:
        return {
            "host": "N/A",
            "port": "N/A",
            "name": "N/A",
            "user": "N/A",
        }
    db_config = connections.databases[db]
    return {
        "host": db_config.get("HOST"),
        "port": db_config.get("PORT"),
        "name": db_config.get("NAME"),
        "user": db_config.get("USER"),
    }


def _conteo_peticiones_una_db_faclatam(connections, db: str) -> Tuple[Any, dict]:
    try:
        db_config = connections.databases[db]
        info = {
            "host": db_config.get("HOST"),
            "port": db_config.get("PORT"),
            "name": db_config.get("NAME"),
            "user": db_config.get("USER"),
        }
        return FaclatamPeticion.objects.using(db).count(), info
    except Exception as e:
        return f"Error: {str(e)}", _db_config_resumen_faclatam(connections, db)


def _conteo_peticiones_por_databases_faclatam(connections) -> Tuple[dict, dict]:
    counts = {}
    db_info = {}
    for db in connections.databases.keys():
        counts[db], db_info[db] = _conteo_peticiones_una_db_faclatam(connections, db)
    return counts, db_info


def _query_param_int_acotado_faclatam(
    request, nombre: str, default: int, minimo: int, maximo: int
) -> int:
    try:
        valor = int(request.query_params.get(nombre, default))
    except (TypeError, ValueError):
        valor = default
    return max(minimo, min(valor, maximo))


def _parametros_enviar_prueba_masiva_faclatam(request) -> dict:
    cantidad = _query_param_int_acotado_faclatam(request, "cantidad", 200, 1, 500)
    documento_id = _query_param_int_acotado_faclatam(
        request, "documento_id", 1, 1, 10**9
    )

    reset_delay = request.query_params.get("reset_delay", "true")
    if isinstance(reset_delay, str):
        reset_delay = reset_delay.lower() in ("true", "1", "yes")
    endpoint = (request.query_params.get("endpoint") or "").strip() or None
    return {
        "cantidad": cantidad,
        "documento_id": documento_id,
        "reset_delay": reset_delay,
        "endpoint": endpoint,
    }


def _reset_delay_mini_servicio_faclatam_si_corresponde(reset_delay: bool):
    if not reset_delay:
        return None
    base_url = (getattr(settings, "FACLATAM_API_URL", "") or "").rstrip("/")
    if not base_url:
        logger.warning("FACLATAM_API_URL no configurado, no se puede resetear delay")
        return None
    try:
        r = requests.get(f"{base_url}/reset", timeout=5)
        return r.status_code == 200
    except Exception as e:
        logger.warning("No se pudo resetear delay del mini servicio: %s", e)
        return None


def _company_id_usuario_autenticado_faclatam(request) -> Optional[int]:
    if not request.user:
        return None
    if not hasattr(request.user, "empresa") or not request.user.empresa:
        return None
    return request.user.empresa.id


def _response_consulta_tercero_error_inesperado(error: Exception) -> Response:
    logger.error("Error al consultar datos de tercero: %s", str(error), exc_info=True)
    return Response(
        {
            "message": f"Error al consultar datos de tercero: {str(error)}",
            "errors": [{"code": "FAC_000", "message": str(error), "field": "general"}],
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def _encolar_consulta_datos_tercero_faclatam(
    *,
    nit: str,
    codigo_dian: str,
    tipo_documento_id: int,
    company_id: Optional[int],
) -> dict:
    endpoint = f"api/customer/{codigo_dian}/{nit}"
    service = FaclatamService(use_url=False)
    return service.crear_peticion_y_enviar_a_cola(
        payload={},
        endpoint=endpoint,
        company_id=company_id,
        documento_id=None,
        method="GET",
        payload_para_cola={
            "contexto_callback": "consulta_datos_tercero",
            "nit": nit,
            "tipo_documento_id": tipo_documento_id,
            "tipo_documento_codigo": codigo_dian,
        },
    )


def _empresa_id_db_debug_faclatam(user) -> Tuple[Optional[int], str]:
    empresa_id = None
    db_name = "default"
    if user and hasattr(user, "empresa") and user.empresa:
        empresa_id = user.empresa.id
        db_name = f"empresa_{empresa_id}"
    return empresa_id, db_name


def _router_db_lectura_faclatam_peticion() -> Any:
    try:
        from ewoa.core.routers import DynamicDatabaseRouter

        router = DynamicDatabaseRouter()
        return router.db_for_read(FaclatamPeticion)
    except Exception as e:
        return f"Error: {str(e)}"


def _debug_usuario_historial_faclatam(request) -> dict:
    return {
        "user": (request.user.username if request.user.is_authenticated else "Anónimo"),
        "empresa_id": (
            request.user.empresa.id
            if request.user.is_authenticated
            and hasattr(request.user, "empresa")
            and request.user.empresa
            else None
        ),
    }


def _cufe_desde_payload_consulta_eventos(peticion) -> Optional[str]:
    payload = peticion.payload or {}
    if not isinstance(payload, dict):
        return None
    doc_ref = payload.get("document_reference", {})
    if not isinstance(doc_ref, dict):
        return None
    return doc_ref.get("cufe")


def _company_id_validated_o_usuario_faclatam(validated: dict, user) -> Optional[int]:
    return validated.get("company_id") or getattr(user, "empresa_id", None)


def _endpoint_config_empresa_faclatam(company_id: int) -> str:
    empresa = get_empresa_from_default(company_id)
    nit = (empresa.nit or "") if empresa else ""
    nit_digits = re.sub(r"\D", "", str(nit)) or "0"
    dv = calcular_dv_nit(nit_digits) if nit_digits != "0" else "0"
    return f"config/{nit_digits}/{dv}"


def _respuesta_config_faclatam_sin_cola(
    payload: dict, message: str, **extra
) -> Response:
    body = {"payload_faclatam": payload, "message": message, **extra}
    return Response(body, status=status.HTTP_200_OK)


def _respuesta_config_faclatam_encolada(
    *,
    payload: dict,
    message: str,
    endpoint: str,
    cola_result: dict,
    peticion_id_key: str = "peticion_id",
    **extra,
) -> Response:
    body = {
        "payload_faclatam": payload,
        "message": message,
        "endpoint": endpoint,
        "peticion_id": cola_result.get(peticion_id_key),
        "sqs_message_id": cola_result.get("sqs_message_id"),
        **extra,
    }
    return Response(body, status=status.HTTP_200_OK)


def _response_software_id_pin_requeridos_faclatam() -> Response:
    return Response(
        {"message": "ID y PIN del software son requeridos."},
        status=status.HTTP_400_BAD_REQUEST,
    )


def _aplicar_filtros_historial_faclatam(queryset, request):
    estado = request.query_params.get("estado")
    if estado:
        queryset = queryset.filter(estado=estado)
    documento_id = request.query_params.get("documento_id")
    if documento_id:
        queryset = queryset.filter(documento_id=documento_id)
    try:
        limit = int(request.query_params.get("limit", 50))
    except (TypeError, ValueError):
        limit = 50
    return queryset[:limit]


def _intentar_encolar_peticion_prueba_masiva_faclatam(
    service: FaclatamService,
    *,
    documento_id: int,
    payload: dict,
    user,
    endpoint: Optional[str],
) -> Tuple[Optional[dict], Optional[dict]]:
    try:
        result = service.enviar_peticion(
            documento_id=documento_id,
            payload=payload,
            user=user,
            endpoint=endpoint,
        )
        return result, None
    except (
        FaclatamDocumentoNotFoundError,
        FaclatamValidationError,
        FaclatamError,
    ) as e:
        return None, {"error": str(e.detail)}
    except Exception as e:
        logger.exception("Error al encolar petición de prueba")
        return None, {"error": str(e)}


def _encolar_peticiones_prueba_masiva_faclatam(
    service: FaclatamService,
    *,
    cantidad: int,
    documento_id: int,
    payload: dict,
    user,
    endpoint: Optional[str],
) -> Tuple[list, list]:
    peticiones = []
    errors = []
    for _ in range(cantidad):
        result, err = _intentar_encolar_peticion_prueba_masiva_faclatam(
            service,
            documento_id=documento_id,
            payload=payload,
            user=user,
            endpoint=endpoint,
        )
        if err is not None:
            errors.append(err)
            break
        peticiones.append(result)
    return peticiones, errors


def _response_faclatam_enviar_error_inesperado(error: Exception) -> Response:
    logger.error("Error inesperado al enviar petición: %s", str(error))
    import traceback

    logger.error(traceback.format_exc())
    return Response(
        {
            "message": f"Error inesperado: {str(error)}",
            "errors": [{"code": "FAC_000", "message": str(error), "field": "general"}],
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def _ultimas_peticiones_debug_faclatam(db_name: str) -> list:
    try:
        peticiones = FaclatamPeticion.objects.using(db_name).order_by("-created_at")[:5]
        return [
            {
                "id": p.id,
                "documento_id": p.documento_id,
                "company_id": p.company_id,
                "estado": p.estado,
                "sqs_message_id": p.sqs_message_id,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in peticiones
        ]
    except Exception as e:
        return [{"error": str(e)}]


class FaclatamViewSet(viewsets.ViewSet):
    """
    ViewSet para manejar peticiones a Faclatam.
    """

    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=["post"], url_path="enviar")
    def enviar(self, request):
        """Encola una petición para ser procesada por Faclatam/DIAN.

        POST /api/inventario/faclatam/enviar/ {     "documento_id": 123,     "payload":
        {...} }
        """
        serializer = FaclatamEnviarSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            service = FaclatamService()
            result = service.enviar_peticion(
                documento_id=serializer.validated_data["documento_id"],
                payload=serializer.validated_data["payload"],
                endpoint=serializer.validated_data.get("endpoint") or None,
                user=request.user,
                method=serializer.validated_data.get("method") or "POST",
            )
            return Response(result, status=status.HTTP_202_ACCEPTED)

        except (
            FaclatamDocumentoNotFoundError,
            FaclatamValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except FaclatamError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            return _response_faclatam_enviar_error_inesperado(e)

    @action(detail=False, methods=["get"], url_path="enviar-prueba-masiva")
    def enviar_prueba_masiva(self, request):
        """Encola N peticiones de prueba en la cola SQS; la Lambda (faclatam-request-
        processor) consume la cola, llama a Faclatam y hace POST al callback del ERP.

        GET /api/inventario/faclatam/enviar-prueba-masiva/?cantidad=100&documento_id=1&reset_delay=true&endpoint=numbering-range
        - reset_delay: true → llama GET {FACLATAM_API_URL}/reset en el mini servicio (delay vuelve a 0).
        - endpoint: opcional (ej. numbering-range); se pasa a enviar_peticion.
        """
        params = _parametros_enviar_prueba_masiva_faclatam(request)
        cantidad = params["cantidad"]
        documento_id = params["documento_id"]
        reset_delay = params["reset_delay"]
        endpoint = params["endpoint"]
        payload = {"documento_id": documento_id}

        reset_ok = _reset_delay_mini_servicio_faclatam_si_corresponde(reset_delay)

        service = FaclatamService()
        peticiones, errors = _encolar_peticiones_prueba_masiva_faclatam(
            service,
            cantidad=cantidad,
            documento_id=documento_id,
            payload=payload,
            user=request.user,
            endpoint=endpoint,
        )

        return Response(
            {
                "encoladas": len(peticiones),
                "reset_delay": reset_ok if reset_delay else None,
                "peticiones": peticiones,
                "errores": errors if errors else None,
            },
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=False, methods=["post"], url_path="consultar-datos-tercero")
    def consultar_datos_tercero(self, request):
        """Consulta datos de tercero desde Faclatam usando SQS.

        POST /api/inventario/faclatam/consultar-datos-tercero/
        {
            "nit": "123456789",
            "tipo_documento_id": 1
        }

        Retorna: {"peticion_id": str, "sqs_message_id": str}
        La respuesta llegará por WebSocket cuando el callback procese la respuesta.
        """
        serializer = ConsultarDatosTerceroSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        nit = serializer.validated_data["nit"]
        tipo_documento_id = serializer.validated_data["tipo_documento_id"]

        try:
            from ewoa.common.models.tercero import TipoDeIdentificacion

            tipo_documento = TipoDeIdentificacion.objects.get(id=tipo_documento_id)
            codigo_dian = tipo_documento.codigo_dian or ""
            company_id = _company_id_usuario_autenticado_faclatam(request)
            result = _encolar_consulta_datos_tercero_faclatam(
                nit=nit,
                codigo_dian=codigo_dian,
                tipo_documento_id=tipo_documento_id,
                company_id=company_id,
            )

            return Response(result, status=status.HTTP_202_ACCEPTED)

        except TipoDeIdentificacion.DoesNotExist:
            return Response(
                {"message": "El tipo de documento no existe", "errors": []},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            return _response_consulta_tercero_error_inesperado(e)

    @action(detail=True, methods=["get"], url_path="estado")
    def consultar_estado(self, request, pk=None):
        """Consulta el estado de una petición.

        GET /api/inventario/faclatam/{id}/estado/
        """
        try:
            from ewoa.core.middleware import get_current_user

            user = get_current_user()
            logger.info(
                f"Consultando estado petición {pk} por usuario: "
                f"{user.username if user else 'Anónimo'}, "
                f"empresa: {user.empresa.id if user and hasattr(user, 'empresa') and user.empresa else 'N/A'}"
            )

            result = FaclatamService.consultar_estado(int(pk))
            return Response(result, status=status.HTTP_200_OK)

        except FaclatamPeticionNotFoundError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.error("Error al consultar estado: %s", str(e))
            return Response(
                {"message": "Error al consultar estado", "errors": []},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="historial")
    def historial(self, request):
        """Consulta el historial de peticiones a Faclatam.

        GET /api/inventario/faclatam/historial/
        Parámetros opcionales:
            - estado: filtrar por estado (PENDIENTE, PROCESANDO, COMPLETADO, ERROR, TIMEOUT)
            - documento_id: filtrar por documento
            - limit: número de resultados (default: 50)
        """
        try:
            queryset = FaclatamPeticion.objects.all().order_by("-created_at")
            queryset = _aplicar_filtros_historial_faclatam(queryset, request)

            historial = [
                _item_historial_peticion_faclatam(peticion) for peticion in queryset
            ]

            return Response(
                {
                    "total": len(historial),
                    "resultados": historial,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error("Error al consultar historial: %s", str(e), exc_info=True)
            return Response(
                {
                    "message": "Error al consultar historial",
                    "errors": [{"error": str(e)}],
                    "debug": _debug_usuario_historial_faclatam(request),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(detail=False, methods=["get"], url_path="debug-info")
    def debug_info(self, request):
        """Endpoint de debug para verificar configuración y estado de peticiones.

        GET /api/inventario/faclatam/debug-info/
        """
        from django.db import connections

        from ewoa.core.middleware import get_current_user

        user = get_current_user()
        empresa_id, db_name = _empresa_id_db_debug_faclatam(user)

        counts, db_info = _conteo_peticiones_por_databases_faclatam(connections)
        ultimas_peticiones = _ultimas_peticiones_debug_faclatam(db_name)
        router_db = _router_db_lectura_faclatam_peticion()

        return Response(
            {
                "user": {
                    "username": user.username if user else "Anónimo",
                    "is_authenticated": user.is_authenticated if user else False,
                    "empresa_id": empresa_id,
                },
                "database": {
                    "current_db": db_name,
                    "router_db_for_faclatam": router_db,
                    "available_dbs": list(connections.databases.keys()),
                    "db_configs": db_info,
                },
                "counts": counts,
                "ultimas_peticiones": ultimas_peticiones,
            },
            status=status.HTTP_200_OK,
        )


def _callback_post_respuesta_tras_estado_resuelto(
    view,
    request,
    *,
    estado_cb: dict,
    peticion: FaclatamPeticion,
    db_name: str,
    document_id: Optional[int],
    company_id: Any,
    sqs_message_id: str,
) -> Response:
    callback_estado = estado_cb["callback_estado"]
    if callback_estado in (
        FaclatamPeticionEstado.ERROR,
        FaclatamPeticionEstado.TIMEOUT,
    ):
        return _finalizar_callback_faclatam_error_o_timeout(
            view,
            callback_estado=callback_estado,
            request=request,
            raw_error=estado_cb["raw_error"],
            mensaje_legible=estado_cb["mensaje_legible"],
            error_parseado=estado_cb["error_parseado"],
            response_data_callback=estado_cb["response_data_callback"],
            mensaje_dian=estado_cb["mensaje_dian"],
            peticion=peticion,
            db_name=db_name,
            document_id=document_id,
            endpoint_peticion=estado_cb["endpoint_peticion"],
            company_id=company_id,
            sqs_message_id=sqs_message_id,
            parse_error_fn=view._parse_error_mensaje_faclatam,
        )

    response_data = _response_data_callback_faclatam(request)
    endpoint = (peticion.endpoint or "").strip()
    return view._finalizar_callback_faclatam_exito(
        request,
        db_name=db_name,
        peticion=peticion,
        document_id=document_id,
        company_id=company_id,
        sqs_message_id=sqs_message_id,
        callback_estado=callback_estado,
        response_data=response_data,
        endpoint=endpoint,
    )


@method_decorator(csrf_exempt, name="dispatch")
class FaclatamCallbackView(APIView):
    """Endpoint para recibir callbacks de Faclatam.

    No requiere autenticación de usuario, solo validación de token por header. Exento de
    CSRF ya que es un webhook externo.
    """

    permission_classes = []  # Sin autenticación requerida

    @staticmethod
    def _parse_error_mensaje_faclatam(error_mensaje: str) -> tuple[str, dict]:
        """Parsea error_mensaje cuando viene como "HTTP 422: ...

        | Body: {\"message\":\"...\",\"errors\":{...}}". Devuelve
        (mensaje_legible_para_usuario, datos_parseados). datos_parseados tiene "message"
        y opcionalmente "errors" si el parseo tuvo éxito.
        """
        if not (error_mensaje or "").strip():
            return ("", {})

        raw = (error_mensaje or "").strip()
        parsed = _parse_error_mensaje_faclatam_desde_body(raw)
        if parsed is not None:
            return parsed
        parsed = _parse_error_mensaje_faclatam_desde_json(raw)
        if parsed is not None:
            return parsed
        return (raw, {})

    def dispatch(self, request, *args, **kwargs):
        """
        Override dispatch para capturar todos los requests que lleguen al callback,
        incluso antes de ejecutar el método HTTP específico.
        """
        logger.info(
            f"[CALLBACK] Request recibido - Method: {request.method}, Path: {request.path}, "
            f"IP: {request.META.get('REMOTE_ADDR', 'N/A')}"
        )

        try:
            response = super().dispatch(request, *args, **kwargs)
            return response
        except Exception as e:
            logger.error(
                f"[CALLBACK] ❌ Error en dispatch de FaclatamCallbackView - "
                f"Method: {request.method}, Path: {request.path}, Error: {str(e)}",
                exc_info=True,
            )
            raise

    def _resolver_estado_callback_faclatam_post(
        self,
        request,
        peticion: FaclatamPeticion,
        document_id: Optional[int],
        sqs_message_id: str,
    ) -> dict:
        (
            callback_estado,
            response_data_callback,
            mensaje_dian,
            lista_dian,
            regla_90_ya_validado,
        ) = _leer_estado_y_errores_dian_callback_faclatam(request, peticion)

        (
            callback_estado,
            raw_error,
            mensaje_legible,
            error_parseado,
            mensaje_dian,
            _lista_dian,
        ) = _aplicar_mensaje_dian_al_estado_callback_faclatam(
            callback_estado=callback_estado,
            mensaje_dian=mensaje_dian,
            lista_dian=lista_dian,
            regla_90_ya_validado=regla_90_ya_validado,
            request=request,
            sqs_message_id=sqs_message_id,
            document_id=document_id,
        )

        callback_estado, raw_error, mensaje_legible, error_parseado = (
            _fusionar_ajuste_success_false_callback_faclatam(
                callback_estado,
                raw_error,
                mensaje_legible,
                error_parseado,
                _ajustar_callback_faclatam_response_success_false(
                    callback_estado=callback_estado,
                    response_data_callback=response_data_callback,
                    peticion=peticion,
                ),
            )
        )

        endpoint_peticion = (peticion.endpoint or "").strip()
        callback_estado, raw_error, mensaje_legible, error_parseado = (
            _refinar_estado_callback_faclatam_post_dian(
                callback_estado=callback_estado,
                endpoint_peticion=endpoint_peticion,
                response_data_callback=response_data_callback,
                raw_error=raw_error,
                mensaje_legible=mensaje_legible,
                error_parseado=error_parseado,
                mensaje_dian=mensaje_dian,
                regla_90_ya_validado=regla_90_ya_validado,
                peticion=peticion,
                document_id=document_id,
            )
        )
        return {
            "callback_estado": callback_estado,
            "raw_error": raw_error,
            "mensaje_legible": mensaje_legible,
            "error_parseado": error_parseado,
            "mensaje_dian": mensaje_dian,
            "response_data_callback": response_data_callback,
            "endpoint_peticion": endpoint_peticion,
        }

    @staticmethod
    def _ejecutar_update_sql_documento_electronico_callback(
        cursor,
        doc_electronico_id: int,
        document_id: int,
        response_data: dict,
        respuesta_procesada: dict,
        regla_90_ya_validado: bool,
    ) -> Optional[dict]:
        updates = []
        params = []

        cufe, is_valid = _append_updates_cufe_y_fechas_doc_electronico_callback(
            respuesta_procesada, updates, params
        )
        tiene_respuesta_dian = _callback_tiene_respuesta_dian(
            response_data, respuesta_procesada
        )
        estado_envio = _append_updates_estado_envio_doc_electronico_callback(
            response_data,
            respuesta_procesada,
            regla_90_ya_validado,
            document_id,
            updates,
            params,
        )

        _append_updates_campos_respuesta_dian_doc_electronico_callback(
            respuesta_procesada,
            response_data,
            tiene_respuesta_dian,
            updates,
            params,
        )

        _append_update_documento_xml_callback_si_corresponde(
            cursor,
            doc_electronico_id,
            respuesta_procesada,
            response_data,
            updates,
            params,
        )

        if not updates:
            logger.warning(
                f"[CALLBACK] No hay campos para actualizar para document_id={document_id}"
            )
            return None

        params.append(doc_electronico_id)
        cursor.execute(
            f"""
            UPDATE inm_documento_electronico
            SET {', '.join(updates)}
            WHERE id = %s
            """,
            params,
        )
        return {
            "doc_electronico_id": doc_electronico_id,
            "estado_envio": estado_envio,
            "cufe": cufe,
            "is_valid": is_valid,
        }

    def _finalizar_callback_faclatam_exito(
        self,
        request,
        *,
        db_name: str,
        peticion: FaclatamPeticion,
        document_id: Optional[int],
        company_id: Any,
        sqs_message_id: str,
        callback_estado: str,
        response_data: dict,
        endpoint: str,
    ) -> Response:
        resp_temprano, respuesta_final = _procesar_callback_exito_por_endpoint_faclatam(
            self,
            db_name=db_name,
            peticion=peticion,
            response_data=response_data,
            sqs_message_id=sqs_message_id,
            document_id=document_id,
            company_id=company_id,
            endpoint=endpoint,
        )
        if resp_temprano is not None:
            return resp_temprano

        _aplicar_config_empresa_exito_callback_faclatam(
            self,
            document_id=document_id,
            endpoint=endpoint,
            company_id=company_id,
            response_data=response_data,
            db_name=db_name,
            peticion=peticion,
        )
        if not _ejecutar_post_exito_pruebas_habilitacion_callback(
            peticion,
            company_id,
            response_data,
            db_name,
            respuesta_final,
        ):
            return _response_callback_faclatam_200(
                sqs_message_id,
                "Callback procesado (rechazo DIAN en pruebas)",
            )
        _marcar_peticion_callback_completada(
            peticion, db_name, endpoint, respuesta_final
        )
        logger.info(
            "[CALLBACK] Callback procesado exitosamente - "
            "sqs_message_id=%s, company_id=%s, document_id=%s, peticion_id=%s, DB=%s",
            sqs_message_id,
            company_id,
            document_id,
            peticion.id,
            db_name,
        )
        _notificar_exito_callback_faclatam_si_corresponde(
            company_id,
            endpoint,
            callback_estado,
            document_id,
            db_name,
            request,
            self._parse_error_mensaje_faclatam,
        )
        return _response_callback_faclatam_200(
            sqs_message_id, "Callback procesado exitosamente"
        )

    @staticmethod
    def _documento_y_electronico_por_id_callback(
        db_name: str, document_id: int, peticion_id: int
    ):
        from ewoa.inventory.models.documentos import Documento, DocumentoElectronico

        documento = Documento.objects.using(db_name).filter(id=document_id).first()
        documento_electronico = (
            DocumentoElectronico.objects.using(db_name)
            .filter(documento_id=document_id)
            .first()
        )
        if not documento_electronico or not documento:
            logger.warning(
                "[CALLBACK] Documento o DocumentoElectronico no encontrado - "
                "document_id=%s peticion_id=%s",
                document_id,
                peticion_id,
            )
            return None, None
        return documento, documento_electronico

    def post(self, request):
        """Procesa el callback de Faclatam.

        POST /api/faclatam/callback
        Headers:
            X-Faclatam-Token: Token de autenticación (debe coincidir con FACLATAM_CALLBACK_TOKEN)
        Body:
            {
                "sqs_message_id": "message-id-string",
                "response": {...},  # Respuesta completa de Faclatam
                "cufe": "...",  # Opcional
                "estado_dian": "...",  # Opcional
                ...
            }
        """
        token_error = _validar_token_callback_faclatam(request)
        if token_error is not None:
            return token_error

        sqs_message_id, company_id, ids_error = (
            _extraer_identificadores_callback_faclatam(request)
        )
        if ids_error is not None:
            return ids_error

        peticion_error, db_name, peticion, document_id = (
            _cargar_peticion_callback_faclatam(company_id, sqs_message_id)
        )
        if peticion_error is not None:
            return peticion_error

        try:
            _registrar_faclatam_callback_log(
                db_name, request, peticion, company_id, sqs_message_id
            )

            estado_cb = self._resolver_estado_callback_faclatam_post(
                request, peticion, document_id, sqs_message_id
            )
            return _callback_post_respuesta_tras_estado_resuelto(
                self,
                request,
                estado_cb=estado_cb,
                peticion=peticion,
                db_name=db_name,
                document_id=document_id,
                company_id=company_id,
                sqs_message_id=sqs_message_id,
            )

        except ValueError as e:
            logger.error(f"[CALLBACK] Error de validación: {str(e)}")
            _marcar_peticion_callback_error_si_company(
                company_id, sqs_message_id, str(e)
            )
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.error(
                f"[CALLBACK] Error inesperado: {str(e)}",
                exc_info=True,
            )
            _marcar_peticion_callback_error_si_company(
                company_id, sqs_message_id, str(e)
            )
            return Response(
                {"error": "Error al procesar callback"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        finally:
            clear_current_db_name()

    @staticmethod
    def _inner_response_exito_config_empresa_faclatam(response_data: dict) -> dict:
        inner = (
            response_data.get("response")
            if isinstance(response_data.get("response"), dict)
            else response_data
        )
        if not inner or not inner.get("success"):
            return {}
        token = (inner.get("token") or "").strip()
        if not token:
            return {}
        return {"token": token}

    @staticmethod
    def _persistir_token_faclatam_en_config_empresa(db_name: str, token: str) -> bool:
        config_key = f"{CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX}"
        try:
            ConfiguracionGeneral.objects.using(db_name).update_or_create(
                configuracion=config_key,
                defaults={"valor_texto": token[:100]},
            )
            logger.info(
                "[CALLBACK] Token Faclatam empresa guardado en BD empresa (%s): %s",
                db_name,
                config_key,
            )
            return True
        except Exception as e:
            logger.warning(
                "[CALLBACK] No se pudo guardar token Faclatam empresa (%s) en %s: %s",
                config_key,
                db_name,
                e,
            )
            return False

    @staticmethod
    def _crear_configs_placeholder_faclatam_empresa(db_name: str) -> None:
        for key in (
            f"{CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX}",
            f"{CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX}",
            f"{CONFIG_KEYSETPRUEBAS_PREFIX}",
        ):
            try:
                ConfiguracionGeneral.objects.using(db_name).get_or_create(
                    configuracion=key,
                    defaults={"valor_texto": ""},
                )
            except Exception as e:
                logger.warning(
                    "[CALLBACK] No se pudo crear configuración general %s en %s: %s",
                    key,
                    db_name,
                    e,
                )

    def _guardar_token_faclatam_empresa_si_exito(
        self, company_id: int, response_data: dict, db_name: str
    ) -> None:
        """
        Si la respuesta del callback de configurar empresa indica éxito y trae token, lo
        guarda en ConfiguracionGeneral (clave faclatam_token_empresa) en la BD de la
        empresa para uso posterior.
        """
        inner_ok = self._inner_response_exito_config_empresa_faclatam(response_data)
        if not inner_ok:
            return
        if not self._persistir_token_faclatam_en_config_empresa(
            db_name, inner_ok["token"]
        ):
            return
        self._crear_configs_placeholder_faclatam_empresa(db_name)

    def _procesar_callback_eventos_cufe(
        self,
        db_name: str,
        peticion,
        response_data: dict,
        sqs_message_id: str,
        document_id: Optional[int],
        company_id: Optional[int] = None,
    ):
        """Procesa callback de consulta de eventos por CUFE.

        Extrae los eventos de la respuesta y los sincroniza en BD si hay documento_id.

        Args:
            db_name: Nombre de la base de datos
            peticion: Instancia de FaclatamPeticion
            response_data: Datos de respuesta de Faclatam (puede tener estructura response.events)
            sqs_message_id: ID del mensaje SQS
            document_id: ID del documento si existe (opcional)
        """
        logger.info(
            "[CALLBACK] Procesando callback de eventos CUFE - peticion_id=%s document_id=%s",
            peticion.id,
            document_id,
        )

        respuesta_normalizada, eventos_response = (
            _normalizar_respuesta_consulta_eventos_cufe_callback(response_data)
        )

        eventos_registrados_count = self._sincronizar_eventos_cufe_documento_callback(
            db_name, peticion, document_id, eventos_response
        )

        peticion.respuesta = respuesta_normalizada

        company_id = _resolver_company_id_peticion_callback_faclatam(
            company_id, peticion, document_id, db_name
        )
        self._notificar_consulta_eventos_cufe_callback(
            company_id,
            peticion,
            respuesta_normalizada,
            eventos_response,
            document_id,
            eventos_registrados_count,
        )

        logger.info(
            "[CALLBACK] Callback eventos CUFE procesado - peticion_id=%s eventos_encontrados=%d",
            peticion.id,
            len(eventos_response),
        )

    def _sincronizar_eventos_cufe_documento_callback(
        self,
        db_name: str,
        peticion,
        document_id: Optional[int],
        eventos_response: list,
    ) -> int:
        if not document_id:
            return 0
        try:
            cufe = _cufe_desde_payload_consulta_eventos(peticion)
            if not (cufe and eventos_response):
                return 0
            eventos_mapeados = _mapear_eventos_faclatam_lista(eventos_response)
            try:
                return self._registrar_eventos_cufe_en_bd_callback(
                    db_name,
                    document_id,
                    eventos_mapeados,
                    peticion.id,
                )
            except Exception as e:
                logger.warning(
                    "[CALLBACK] Error al sincronizar eventos en BD "
                    "(no crítico) - peticion_id=%s error=%s",
                    peticion.id,
                    str(e),
                    exc_info=True,
                )
        except Exception as e:
            logger.warning(
                "[CALLBACK] Error al procesar eventos para documento (no crítico) - "
                "peticion_id=%s document_id=%s error=%s",
                peticion.id,
                document_id,
                str(e),
                exc_info=True,
            )
        return 0

    def _notificar_consulta_eventos_cufe_callback(
        self,
        company_id: Optional[int],
        peticion,
        respuesta_normalizada: dict,
        eventos_response: list,
        document_id: Optional[int],
        eventos_registrados_count: int,
    ) -> None:
        logger.info(
            "[CALLBACK] company_id para notificación: %s (peticion_id=%s)",
            company_id,
            peticion.id,
        )
        if not company_id:
            return
        try:
            from ewoa.core.services.notification_service import (
                enviar_notificacion_empresa,
            )

            nivel, titulo, mensaje = _nivel_titulo_mensaje_notificacion_eventos_cufe(
                respuesta_normalizada,
                eventos_response,
                document_id,
                eventos_registrados_count,
            )
            enviar_notificacion_empresa(
                empresa_id=company_id,
                titulo=titulo,
                mensaje=mensaje,
                nivel=nivel,
            )
            logger.info(
                "[CALLBACK] Notificación enviada para consulta de eventos - "
                "company_id=%s eventos=%s",
                company_id,
                len(eventos_response),
            )
        except Exception as e:
            logger.warning(
                "[CALLBACK] Error al enviar notificación WebSocket para eventos: %s",
                str(e),
                exc_info=True,
            )

    def _procesar_callback_consulta_datos_tercero(
        self,
        db_name: str,
        peticion,
        response_data: dict,
        sqs_message_id: str,
        company_id: Optional[int],
    ):
        """Procesa callback de consulta de datos de tercero desde Faclatam.

        Extrae los datos del tercero y los envía por WebSocket para autocompletar el formulario.

        Args:
            db_name: Nombre de la base de datos
            peticion: Instancia de FaclatamPeticion
            response_data: Datos de respuesta de Faclatam
            sqs_message_id: ID del mensaje SQS
            company_id: ID de la empresa
        """
        logger.info(
            "[CALLBACK] Procesando callback de consulta de datos de tercero - peticion_id=%s",
            peticion.id,
        )

        payload = peticion.payload or {}
        nit = payload.get("nit", "")
        tipo_documento_id = payload.get("tipo_documento_id")
        datos_tercero = _plantilla_datos_tercero_integracion_callback(payload)

        try:
            self._finalizar_consulta_datos_tercero_callback(
                db_name,
                peticion,
                response_data,
                datos_tercero,
                tipo_documento_id,
                company_id,
                nit,
            )
        except Exception as e:
            _guardar_error_consulta_tercero_callback(
                db_name, peticion, datos_tercero, e
            )

    def _finalizar_consulta_datos_tercero_callback(
        self,
        db_name: str,
        peticion,
        response_data: dict,
        datos_tercero: dict,
        tipo_documento_id: Any,
        company_id: Optional[int],
        nit: str,
    ) -> None:
        success = _rellenar_datos_tercero_desde_response_faclatam(
            db_name,
            response_data,
            datos_tercero,
            tipo_documento_id,
            separar_nombres_apellidos_faclatam,
        )
        peticion.respuesta = {
            "success": success,
            "datos_tercero": datos_tercero,
            "message": response_data.get("message", ""),
        }
        peticion.save(using=db_name, update_fields=["respuesta", "updated_at"])
        if company_id:
            _notificar_consulta_datos_tercero_callback(
                company_id, peticion, datos_tercero, success, nit
            )
        logger.info(
            "[CALLBACK] Callback consulta datos tercero procesado - peticion_id=%s nit=%s success=%s",
            peticion.id,
            nit,
            success,
        )

    @staticmethod
    def _tipo_rechazo_dian_para_envio_evento(
        db_name: str, type_rejection_id: Any, peticion_id: int
    ):
        if not type_rejection_id:
            return None
        from ewoa.inventory.models.evento_documento_electronico import (
            DianTipoRechazoEvento,
        )

        try:
            return DianTipoRechazoEvento.objects.using(db_name).get(
                id=type_rejection_id, activo=True
            )
        except DianTipoRechazoEvento.DoesNotExist:
            logger.warning(
                "[CALLBACK] TipoRechazoEvento no encontrado id=%s - peticion_id=%s",
                type_rejection_id,
                peticion_id,
            )
            return None

    def _persistir_log_envio_evento_callback(
        self,
        db_name: str,
        log_evento,
        *,
        documento,
        documento_electronico,
        event_id: Any,
        tipo_rechazo_obj,
        success: bool,
        message: str,
        payload: dict,
        respuesta_normalizada: dict,
        peticion,
        document_id: int,
    ) -> None:
        if log_evento:
            self._actualizar_log_envio_evento_existente_callback(
                db_name,
                log_evento,
                success,
                message,
                respuesta_normalizada,
                peticion.id,
                document_id,
                event_id,
            )
            return
        self._crear_log_envio_evento_desde_callback(
            db_name,
            documento=documento,
            documento_electronico=documento_electronico,
            event_id=event_id,
            tipo_rechazo_obj=tipo_rechazo_obj,
            success=success,
            message=message,
            payload=payload,
            respuesta_normalizada=respuesta_normalizada,
            peticion_id=peticion.id,
            document_id=document_id,
        )

    @staticmethod
    def _actualizar_log_envio_evento_existente_callback(
        db_name: str,
        log_evento,
        success: bool,
        message: str,
        respuesta_normalizada: dict,
        peticion_id: int,
        document_id: int,
        event_id: Any,
    ) -> None:
        log_evento.exito = success
        log_evento.mensaje_respuesta = message
        log_evento.response_recibido = respuesta_normalizada
        log_evento.save(
            using=db_name,
            update_fields=[
                "exito",
                "mensaje_respuesta",
                "response_recibido",
                "updated_at",
            ],
        )
        logger.info(
            "[CALLBACK] Log de evento actualizado - peticion_id=%s "
            "document_id=%s tipo_evento=%s success=%s",
            peticion_id,
            document_id,
            event_id,
            success,
        )

    @staticmethod
    def _crear_log_envio_evento_desde_callback(
        db_name: str,
        *,
        documento,
        documento_electronico,
        event_id: Any,
        tipo_rechazo_obj,
        success: bool,
        message: str,
        payload: dict,
        respuesta_normalizada: dict,
        peticion_id: int,
        document_id: int,
    ) -> None:
        from ewoa.inventory.models.evento_documento_electronico import (
            DocumentoElectronicoLogEvento,
        )

        DocumentoElectronicoLogEvento.objects.using(db_name).create(
            documento=documento,
            documento_electronico=documento_electronico,
            tipo_evento=event_id,
            tipo_rechazo=tipo_rechazo_obj,
            fecha_hora=timezone.now(),
            exito=success,
            mensaje_respuesta=message,
            payload_enviado=payload,
            response_recibido=respuesta_normalizada,
        )
        logger.info(
            "[CALLBACK] Log de evento creado desde callback - peticion_id=%s "
            "document_id=%s tipo_evento=%s success=%s",
            peticion_id,
            document_id,
            event_id,
            success,
        )

    @staticmethod
    def _evaluar_sync_evento_dian_tras_envio_callback(
        success: bool,
        message: str,
        rechazo_plazo_tacita: bool,
    ) -> tuple[bool, bool]:
        evento_ya_registrado = (
            not rechazo_plazo_tacita
            and _mensaje_indica_evento_dian_ya_registrado(message)
        )
        debe_sync = not rechazo_plazo_tacita and (success or evento_ya_registrado)
        return debe_sync, evento_ya_registrado

    def _upsert_documento_electronico_evento_tras_envio(
        self,
        db_name: str,
        *,
        documento_electronico,
        event_id: Any,
        tipo_rechazo_obj,
        date_issue: Any,
        respuesta_normalizada: dict,
        peticion,
        document_id: int,
        success: bool,
        evento_ya_registrado: bool,
    ) -> None:
        from ewoa.inventory.models.evento_documento_electronico import (
            DocumentoElectronicoEvento,
            TipoEventoDianChoices,
        )
        from ewoa.inventory.services.folio_resumen_service import (
            obtener_proximo_inc_folio_disponible,
        )

        evento_existente = (
            DocumentoElectronicoEvento.objects.using(db_name)
            .filter(
                documento_electronico=documento_electronico,
                tipo_evento=event_id,
            )
            .first()
        )
        if evento_existente:
            logger.info(
                "[CALLBACK] Evento ya existe, actualizando respuesta - "
                "peticion_id=%s document_id=%s tipo_evento=%s",
                peticion.id,
                document_id,
                event_id,
            )
            evento_existente.respuesta = respuesta_normalizada
            evento_existente.save(
                using=db_name,
                update_fields=["respuesta", "updated_at"],
            )
            return

        inc_folio_obj = None
        if event_id == TipoEventoDianChoices.ACUSE_RECIBIDO:
            inc_folio_obj = obtener_proximo_inc_folio_disponible(db_name)
        DocumentoElectronicoEvento.objects.using(db_name).create(
            documento_electronico=documento_electronico,
            tipo_evento=event_id,
            tipo_rechazo=tipo_rechazo_obj,
            fecha_envio=_parse_fecha_envio_evento_dian(date_issue),
            respuesta=respuesta_normalizada,
            inc_folio=inc_folio_obj,
        )
        logger.info(
            "[CALLBACK] Evento creado/actualizado - peticion_id=%s document_id=%s "
            "tipo_evento=%s success=%s evento_ya_registrado=%s",
            peticion.id,
            document_id,
            event_id,
            success,
            evento_ya_registrado,
        )

    def _sincronizar_doc_electronico_evento_tras_envio(
        self,
        db_name: str,
        *,
        documento_electronico,
        event_id: Any,
        tipo_rechazo_obj,
        success: bool,
        message: str,
        rechazo_plazo_tacita: bool,
        date_issue: Any,
        respuesta_normalizada: dict,
        peticion,
        document_id: int,
    ) -> None:
        debe_sync, evento_ya_registrado = (
            self._evaluar_sync_evento_dian_tras_envio_callback(
                success, message, rechazo_plazo_tacita
            )
        )
        if not debe_sync:
            logger.info(
                "[CALLBACK] Evento falló, solo log actualizado - peticion_id=%s "
                "document_id=%s tipo_evento=%s message=%s",
                peticion.id,
                document_id,
                event_id,
                message,
            )
            return

        self._upsert_documento_electronico_evento_tras_envio(
            db_name,
            documento_electronico=documento_electronico,
            event_id=event_id,
            tipo_rechazo_obj=tipo_rechazo_obj,
            date_issue=date_issue,
            respuesta_normalizada=respuesta_normalizada,
            peticion=peticion,
            document_id=document_id,
            success=success,
            evento_ya_registrado=evento_ya_registrado,
        )

    def _parse_siguiente_evento_secuencial_dian(
        self, eventos_siguientes: list
    ) -> Optional[tuple[Any, list, Any]]:
        if not isinstance(eventos_siguientes, list) or not eventos_siguientes:
            return None
        siguiente = eventos_siguientes[0]
        tail = eventos_siguientes[1:]
        tipo_sig = _tipo_evento_dian_int_desde_item_secuencial(siguiente)
        if tipo_sig is None:
            return None
        return tipo_sig, tail, siguiente.get("tipo_rechazo")

    def _payload_endpoint_siguiente_evento_dian(
        self,
        documento,
        documento_electronico,
        *,
        tipo_sig: int,
        usar_xml: bool,
        tipo_rechazo_sig: Any,
    ) -> Optional[tuple[dict, str]]:
        cufe = (documento_electronico.cufe or "").strip()
        xml = (documento_electronico.documento_xml or "").strip()
        if usar_xml and xml:
            next_payload, endpoint_sig = _payload_siguiente_evento_xml_faclatam(
                documento, tipo_sig, usar_xml, xml
            )
        elif cufe:
            next_payload, endpoint_sig = _payload_siguiente_evento_cufe_faclatam(
                tipo_sig, usar_xml, cufe
            )
        else:
            return None
        _anadir_rechazo_payload_siguiente_evento_dian(
            next_payload, tipo_sig, tipo_rechazo_sig
        )
        return next_payload, endpoint_sig

    def _encolar_siguiente_evento_dian_secuencial(
        self,
        db_name: str,
        peticion,
        documento,
        documento_electronico,
        company_id: int,
        document_id: int,
        success: bool,
    ) -> None:
        if not success or not company_id:
            return
        eventos_siguientes = getattr(peticion, "eventos_siguientes", None) or []
        parsed = self._parse_siguiente_evento_secuencial_dian(eventos_siguientes)
        if parsed is None:
            return
        tipo_sig, tail, tipo_rechazo_sig = parsed
        try:
            from ewoa.inventory.validators.evento_secuencia_validator import (
                EventoSecuenciaValidator,
            )

            EventoSecuenciaValidator(documento_electronico).validar_evento(
                tipo_sig, tipo_rechazo_sig
            )
        except Exception as val_err:
            logger.warning(
                "[CALLBACK] Siguiente evento no válido, no se encadena - "
                "document_id=%s tipo=%s: %s",
                document_id,
                tipo_sig,
                val_err,
            )
            return

        payload_actual = peticion.payload or {}
        usar_xml = payload_actual.get("usar_xml_eventos", False)
        armado = self._payload_endpoint_siguiente_evento_dian(
            documento,
            documento_electronico,
            tipo_sig=tipo_sig,
            usar_xml=usar_xml,
            tipo_rechazo_sig=tipo_rechazo_sig,
        )
        if armado is None:
            logger.warning(
                "[CALLBACK] No hay CUFE ni XML para encolar siguiente evento - "
                "document_id=%s",
                document_id,
            )
            return
        next_payload, endpoint_sig = armado
        self._enviar_siguiente_evento_a_cola_faclatam(
            next_payload,
            endpoint_sig,
            company_id,
            document_id,
            tipo_sig,
            peticion.id,
            tail,
        )

    @staticmethod
    def _enviar_siguiente_evento_a_cola_faclatam(
        next_payload: dict,
        endpoint_sig: str,
        company_id: int,
        document_id: int,
        tipo_sig: int,
        peticion_id: int,
        tail: list,
    ) -> None:
        try:
            FaclatamService().crear_peticion_y_enviar_a_cola(
                payload=next_payload,
                endpoint=endpoint_sig,
                company_id=company_id,
                documento_id=document_id,
                method="POST",
                eventos_siguientes=tail if tail else None,
            )
            logger.info(
                "[CALLBACK] Siguiente evento encolado - document_id=%s tipo=%s "
                "peticion_anterior=%s",
                document_id,
                tipo_sig,
                peticion_id,
            )
        except Exception as enc_err:
            logger.exception(
                "[CALLBACK] Error al encolar siguiente evento - document_id=%s "
                "tipo=%s: %s",
                document_id,
                tipo_sig,
                enc_err,
            )

    def _aplicar_envio_evento_en_documento_callback(
        self,
        db_name: str,
        peticion,
        document_id: int,
        company_id: Optional[int],
        type_rejection_id: Any,
        event_id: Any,
        success: bool,
        message: str,
        rechazo_plazo_tacita: bool,
        date_issue: Any,
        respuesta_normalizada: dict,
        payload: dict,
    ) -> None:
        from django.db import transaction

        documento, documento_electronico = (
            self._documento_y_electronico_por_id_callback(
                db_name, document_id, peticion.id
            )
        )
        if not documento_electronico or not documento:
            return

        tipo_rechazo_obj = self._tipo_rechazo_dian_para_envio_evento(
            db_name, type_rejection_id, peticion.id
        )
        with transaction.atomic(using=db_name):
            log_evento = _buscar_log_evento_envio_callback(
                db_name,
                documento,
                documento_electronico,
                event_id,
                peticion.id,
            )
            self._persistir_log_envio_evento_callback(
                db_name,
                log_evento,
                documento=documento,
                documento_electronico=documento_electronico,
                event_id=event_id,
                tipo_rechazo_obj=tipo_rechazo_obj,
                success=success,
                message=message,
                payload=payload,
                respuesta_normalizada=respuesta_normalizada,
                peticion=peticion,
                document_id=document_id,
            )
            self._sincronizar_doc_electronico_evento_tras_envio(
                db_name,
                documento_electronico=documento_electronico,
                event_id=event_id,
                tipo_rechazo_obj=tipo_rechazo_obj,
                success=success,
                message=message,
                rechazo_plazo_tacita=rechazo_plazo_tacita,
                date_issue=date_issue,
                respuesta_normalizada=respuesta_normalizada,
                peticion=peticion,
                document_id=document_id,
            )
            self._encolar_siguiente_evento_dian_secuencial(
                db_name,
                peticion,
                documento,
                documento_electronico,
                company_id,
                document_id,
                success,
            )

    @staticmethod
    def _mapa_dian_code_tipo_evento_cufe_callback():
        from ewoa.inventory.models.evento_documento_electronico import (
            TipoEventoDianChoices,
        )

        return {
            "030": TipoEventoDianChoices.ACUSE_RECIBIDO,
            "031": TipoEventoDianChoices.RECLAMO,
            "032": TipoEventoDianChoices.RECIBO_BIEN,
            "033": TipoEventoDianChoices.ACEPTACION_EXPRESA,
            "034": TipoEventoDianChoices.ACEPTACION_TACITA,
        }

    @staticmethod
    def _fecha_evento_desde_mapeo_cufe(fecha_str: str):
        from datetime import datetime

        try:
            return datetime.strptime(fecha_str[:10], "%Y-%m-%d").replace(
                tzinfo=timezone.get_current_timezone()
            )
        except (ValueError, TypeError):
            return timezone.now()

    def _crear_evento_cufe_si_no_existe(
        self,
        db_name: str,
        documento_electronico,
        evento: dict,
        dian_code_map: dict,
    ) -> bool:
        from ewoa.inventory.models.evento_documento_electronico import (
            DocumentoElectronicoEvento,
            TipoEventoDianChoices,
        )
        from ewoa.inventory.services.folio_resumen_service import (
            obtener_proximo_inc_folio_disponible,
        )

        dian_code = evento.get("dian_code")
        tipo_evento = dian_code_map.get(dian_code)
        if not tipo_evento:
            return False
        existe = (
            DocumentoElectronicoEvento.objects.using(db_name)
            .filter(
                documento_electronico=documento_electronico,
                tipo_evento=tipo_evento,
            )
            .exists()
        )
        if existe:
            return False
        inc_folio_sync = None
        if tipo_evento == TipoEventoDianChoices.ACUSE_RECIBIDO:
            inc_folio_sync = obtener_proximo_inc_folio_disponible(db_name)
        fecha_evento = self._fecha_evento_desde_mapeo_cufe(evento.get("date", ""))
        DocumentoElectronicoEvento.objects.using(db_name).create(
            documento_electronico=documento_electronico,
            tipo_evento=tipo_evento,
            fecha_envio=fecha_evento,
            respuesta=evento,
            inc_folio=inc_folio_sync,
        )
        return True

    def _registrar_eventos_cufe_en_bd_callback(
        self,
        db_name: str,
        document_id: int,
        eventos_mapeados: list,
        peticion_id: int,
    ) -> int:
        from django.db import transaction

        from ewoa.inventory.services.consulta_eventos_cufe_service import (
            ConsultaEventosCufeService,
        )

        dian_code_map = self._mapa_dian_code_tipo_evento_cufe_callback()
        servicio = ConsultaEventosCufeService(documento_id=document_id)
        servicio._cargar_documento_electronico()
        registrados = 0
        with transaction.atomic(using=db_name):
            for evento in eventos_mapeados:
                if self._crear_evento_cufe_si_no_existe(
                    db_name,
                    servicio.documento_electronico,
                    evento,
                    dian_code_map,
                ):
                    registrados += 1
        logger.info(
            "[CALLBACK] Eventos sincronizados en BD - peticion_id=%s "
            "document_id=%s eventos_registrados=%d",
            peticion_id,
            document_id,
            registrados,
        )
        return registrados

    @staticmethod
    def _event_ids_desde_payload_envio_callback(peticion) -> Tuple[Any, Any, dict]:
        payload = peticion.payload or {}
        return payload.get("event_id"), payload.get("type_rejection_id"), payload

    @staticmethod
    def _guardar_peticion_envio_evento_sin_event_id(
        peticion, response_data: dict
    ) -> None:
        logger.warning(
            "[CALLBACK] No se encontró event_id en payload - peticion_id=%s",
            peticion.id,
        )
        peticion.respuesta = response_data

    def _normalizar_evaluacion_envio_evento_callback(
        self,
        peticion,
        response_data: dict,
        *,
        event_id: Any,
        type_rejection_id: Any,
    ) -> Tuple[dict, dict]:
        inner_response = _extraer_inner_response_envio_evento_faclatam(response_data)
        campos = _campos_inner_response_envio_evento_faclatam(inner_response)
        evaluacion = _resolver_success_envio_evento_callback_faclatam(
            inner_response,
            response_data,
            success=campos["success"],
            message=campos["message"],
            cude=campos["cude"],
            peticion_id=peticion.id,
            event_id=event_id,
        )
        respuesta_normalizada = _construir_respuesta_normalizada_envio_evento_faclatam(
            evaluacion,
            event_id=event_id,
            type_rejection_id=type_rejection_id,
            date_issue=campos["date_issue"],
            seller_id=campos["seller_id"],
            seller_name=campos["seller_name"],
            invoice_number=campos["invoice_number"],
            invoice_cufe=campos["invoice_cufe"],
        )
        return respuesta_normalizada, {**evaluacion, **campos}

    def _aplicar_envio_evento_documento_callback_si_id(
        self,
        db_name: str,
        peticion,
        document_id: Optional[int],
        company_id: Optional[int],
        type_rejection_id: Any,
        event_id: Any,
        evaluacion_campos: dict,
        respuesta_normalizada: dict,
        payload: dict,
    ) -> None:
        if not document_id:
            return
        try:
            self._aplicar_envio_evento_en_documento_callback(
                db_name,
                peticion,
                document_id,
                company_id,
                type_rejection_id,
                event_id,
                evaluacion_campos["success"],
                evaluacion_campos["message"],
                evaluacion_campos["rechazo_plazo_tacita"],
                evaluacion_campos["date_issue"],
                respuesta_normalizada,
                payload,
            )
        except Exception as e:
            logger.error(
                "[CALLBACK] Error al crear evento en BD (no crítico) - "
                "peticion_id=%s document_id=%s error=%s",
                peticion.id,
                document_id,
                str(e),
                exc_info=True,
            )

    def _procesar_inner_envio_evento_en_documento_callback(
        self,
        db_name: str,
        peticion,
        response_data: dict,
        document_id: Optional[int],
        company_id: Optional[int],
        *,
        event_id: Any,
        type_rejection_id: Any,
        payload: dict,
    ) -> dict:
        respuesta_normalizada, evaluacion_campos = (
            self._normalizar_evaluacion_envio_evento_callback(
                peticion,
                response_data,
                event_id=event_id,
                type_rejection_id=type_rejection_id,
            )
        )
        self._aplicar_envio_evento_documento_callback_si_id(
            db_name,
            peticion,
            document_id,
            company_id,
            type_rejection_id,
            event_id,
            evaluacion_campos,
            respuesta_normalizada,
            payload,
        )
        return respuesta_normalizada

    def _procesar_callback_envio_evento(
        self,
        db_name: str,
        peticion,
        response_data: dict,
        sqs_message_id: str,
        document_id: Optional[int],
        company_id: Optional[int] = None,
    ):
        """Procesa callback de envío de eventos DIAN (send-event-data o send-event).
        Crea el registro DocumentoElectronicoEvento si la respuesta es exitosa. Si la
        petición tiene eventos_siguientes y el envío fue exitoso, encola el siguiente
        evento a SQS (envío secuencial uno por uno).

        Args:
            db_name: Nombre de la base de datos
            peticion: Instancia de FaclatamPeticion
            response_data: Datos de respuesta de Faclatam
            sqs_message_id: ID del mensaje SQS
            document_id: ID del documento si existe (opcional)
            company_id: ID de la empresa (para encolar siguiente evento)
        """
        logger.info(
            "[CALLBACK] Procesando callback de envío de evento - peticion_id=%s document_id=%s endpoint=%s",
            peticion.id,
            document_id,
            peticion.endpoint,
        )

        event_id, type_rejection_id, payload = (
            self._event_ids_desde_payload_envio_callback(peticion)
        )

        if not event_id:
            self._guardar_peticion_envio_evento_sin_event_id(peticion, response_data)
            return

        respuesta_normalizada = self._procesar_inner_envio_evento_en_documento_callback(
            db_name,
            peticion,
            response_data,
            document_id,
            company_id,
            event_id=event_id,
            type_rejection_id=type_rejection_id,
            payload=payload,
        )
        peticion.respuesta = respuesta_normalizada
        logger.info(
            "[CALLBACK] Callback envío evento procesado - peticion_id=%s event_id=%s success=%s",
            peticion.id,
            event_id,
            respuesta_normalizada.get("success"),
        )

    @staticmethod
    def _response_callback_resolucion_guardada(sqs_message_id: str) -> Response:
        return _response_callback_faclatam_200(sqs_message_id, "Callback procesado")

    @staticmethod
    def _guardar_peticion_callback_resolucion_error(
        peticion,
        db_name: str,
        response_data: dict,
        error_mensaje: str,
    ) -> None:
        peticion.estado = FaclatamPeticionEstado.ERROR
        peticion.error_mensaje = error_mensaje
        peticion.respuesta = response_data
        peticion.procesado_at = timezone.now()
        peticion.save(
            using=db_name,
            update_fields=[
                "estado",
                "error_mensaje",
                "respuesta",
                "procesado_at",
                "updated_at",
            ],
        )

    @staticmethod
    def _mensaje_error_resolucion_callback_faclatam(exc: Exception) -> str:
        if isinstance(exc, ResolucionesValidationError):
            detail = exc.detail
            if isinstance(detail, dict):
                return detail.get("message", str(exc))
            return str(detail)
        return str(exc)

    def _finalizar_callback_resolucion_error(
        self,
        peticion,
        db_name: str,
        response_data: dict,
        sqs_message_id: str,
        error_mensaje: str,
    ) -> Response:
        self._guardar_peticion_callback_resolucion_error(
            peticion, db_name, response_data, error_mensaje
        )
        return self._response_callback_resolucion_guardada(sqs_message_id)

    def _ejecutar_resolucion_desde_callback_faclatam(
        self,
        db_name: str,
        peticion,
        response_data: dict,
        is_numbering: bool,
    ) -> None:
        if is_numbering:
            ResolucionesService.encolar_config_resolution_desde_callback_numbering(
                db_name, peticion, response_data
            )
            return
        ResolucionesService.crear_resolucion_desde_callback_faclatam(
            db_name, peticion, response_data
        )

    def _procesar_callback_resolucion(
        self, db_name: str, peticion, response_data: dict, sqs_message_id: str
    ):
        """Procesa callback de resolución: numbering-range → encolar config/resolution;
        config/resolution → crear Resolucion en ERP.

        Siempre 200 OK al Lambda. Returns Response si hay que devolver ya (éxito o error
        guardado); None para seguir a COMPLETADO.
        """
        endpoint = (peticion.endpoint or "").strip()
        is_numbering = endpoint == ENDPOINT_NUMBERING_RANGE
        try:
            self._ejecutar_resolucion_desde_callback_faclatam(
                db_name, peticion, response_data, is_numbering
            )
        except ResolucionesValidationError as e:
            return self._finalizar_callback_resolucion_error(
                peticion,
                db_name,
                response_data,
                sqs_message_id,
                self._mensaje_error_resolucion_callback_faclatam(e),
            )
        except Exception as e:
            logger.exception(
                "[CALLBACK] Error inesperado en callback de resolución: %s",
                e,
            )
            return self._finalizar_callback_resolucion_error(
                peticion,
                db_name,
                response_data,
                sqs_message_id,
                self._mensaje_error_resolucion_callback_faclatam(e),
            )
        return None

    def _mapear_estado_dian_a_estado_envio(self, estado_dian: str) -> int:
        """Mapea el estado recibido de Faclatam/DIAN a los valores numéricos de
        EstadoEnvioChoices.

        Args:
            estado_dian: String con el estado recibido (ej: "COMPLETADO", "ERROR", etc.)

        Returns:
            int: Valor numérico correspondiente a EstadoEnvioChoices
        """
        return _mapear_estado_dian_a_estado_envio_faclatam(estado_dian)

    @staticmethod
    def _doc_electronico_id_reciente_cursor_callback(cursor, document_id: int) -> int:
        cursor.execute(
            """
            SELECT id FROM inm_documento_electronico
            WHERE documento_id = %s
            ORDER BY created_at DESC
            LIMIT 1
            """,
            [document_id],
        )
        result = cursor.fetchone()
        if not result:
            logger.warning(
                f"[CALLBACK] DocumentoElectronico no encontrado para document_id={document_id}"
            )
            raise ValueError(
                f"DocumentoElectronico no encontrado para documento {document_id}"
            )
        return result[0]

    def _update_documento_electronico(
        self,
        db_name: str,
        document_id: int,
        response_data: dict,
        sqs_message_id: str,
        company_id: Optional[int] = None,
    ):
        """Actualiza el DocumentoElectronico en la DB de la empresa usando
        procesar_respuesta_dian.

        Args:
            db_name: Nombre de la conexión a la DB de la empresa
            document_id: ID del documento
            response_data: Datos de respuesta de Faclatam/DIAN
            sqs_message_id: SQS Message ID de la petición (para logging)
            company_id: ID SuscriptorEmpresa (para encolar send-email con callback correcto)
        """
        respuesta_procesada = _procesar_respuesta_dian_update_doc_electronico_callback(
            response_data, document_id, sqs_message_id
        )

        regla_90_ya_validado = _aplicar_regla_90_a_respuesta_procesada_callback(
            respuesta_procesada, response_data
        )

        with connections[db_name].cursor() as cursor:
            doc_electronico_id = self._doc_electronico_id_reciente_cursor_callback(
                cursor, document_id
            )

            log_info = self._ejecutar_update_sql_documento_electronico_callback(
                cursor,
                doc_electronico_id,
                document_id,
                response_data,
                respuesta_procesada,
                regla_90_ya_validado,
            )
            if log_info is None:
                return

            logger.info(
                f"[CALLBACK] DocumentoElectronico actualizado - "
                f"doc_electronico_id={log_info['doc_electronico_id']}, "
                f"estado_envio={log_info['estado_envio']}, "
                f"cufe={log_info['cufe']}, is_valid={log_info['is_valid']}"
            )

            cufe = log_info.get("cufe")
            if cufe:
                _intentar_envio_correo_automatico_tras_cufe_callback(
                    db_name=db_name,
                    document_id=document_id,
                    company_id=company_id,
                )

    def get(self, request):
        """
        Método GET no permitido.
        """
        return Response(
            {"error": "Este endpoint solo acepta POST"},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def put(self, request):
        """
        Método PUT no permitido.
        """
        return Response(
            {"error": "Método PUT no permitido. Use POST."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def patch(self, request):
        """
        Método PATCH no permitido.
        """
        return Response(
            {"error": "Método PATCH no permitido. Use POST."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )


class ConfigurarEmpresaFaclatamView(APIView):
    """
    Construye el JSON para configurar empresa en Faclatam (Anexo 1 - Datos para Faclatam).
    POST con los parámetros; responde con el payload listo para enviar a Faclatam.
    Solo requiere autenticación (IsAuthenticated).
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ConfigurarEmpresaFaclatamSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        # company_id en body tiene prioridad (permite enviar a cola sin tener empresa en el usuario)
        validated = serializer.validated_data
        company_id = _company_id_validated_o_usuario_faclatam(validated, request.user)
        payload = FaclatamService.construir_payload_empresa_faclatam(
            validated_data=validated,
            user=request.user,
        )
        if company_id is not None:
            endpoint = _endpoint_config_empresa_faclatam(company_id)
            service = FaclatamService()
            cola_result = service.crear_peticion_y_enviar_a_cola(
                payload=payload,
                endpoint=endpoint,
                company_id=company_id,
            )
            return _respuesta_config_faclatam_encolada(
                payload=payload,
                message="Payload enviado a cola (configurar empresa).",
                endpoint=endpoint,
                cola_result=cola_result,
            )
        return _respuesta_config_faclatam_sin_cola(
            payload,
            "Payload listo para Faclatam (usuario sin empresa; no enviado a cola).",
        )


class ConfigurarSoftwareFaclatamView(APIView):
    """Configurar software en Faclatam: Factura de venta, Doc.

    Equivalente POS o Doc. Soporte. POST con tipo (factura | eqdocs | soporte) y
    opcional company_id. Envía a cola con id/pin quemados.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ConfigurarSoftwareFaclatamSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data
        software_id = validated.get("software_id")
        software_pin = validated.get("software_pin")
        if not software_id or not software_pin:
            return _response_software_id_pin_requeridos_faclatam()
        company_id = _company_id_validated_o_usuario_faclatam(validated, request.user)
        tipo = validated.get("tipo") or TIPO_CONFIG_SOFTWARE_FACTURA
        payload, endpoint = FaclatamService.get_payload_endpoint_software(
            tipo, software_id, software_pin
        )
        if company_id is not None:
            service = FaclatamService()
            cola_result = service.crear_peticion_y_enviar_a_cola(
                payload=payload,
                endpoint=endpoint,
                company_id=company_id,
                method=METHOD_PUT,
            )
            return _respuesta_config_faclatam_encolada(
                payload=payload,
                message="Payload enviado a cola (configurar software).",
                endpoint=endpoint,
                cola_result=cola_result,
                tipo=tipo,
            )
        return _respuesta_config_faclatam_sin_cola(
            payload,
            "Payload listo (indique company_id o usuario con empresa para enviar a cola).",
            endpoint=endpoint,
            tipo=tipo,
        )


class ConfigurarEnvironmentFaclatamView(APIView):
    """Configurar environment en Faclatam (config/environment, método PUT).

    POST con body opcional: { "type_environment_id": 1 }. Solo eso se envía en el payload a la cola.
    Requiere company_id o usuario con empresa para enviar a la cola.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ConfigurarEnvironmentFaclatamSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data
        company_id = _company_id_validated_o_usuario_faclatam(validated, request.user)
        payload = {"type_environment_id": validated["type_environment_id"]}
        if company_id is not None:
            service = FaclatamService()
            cola_result = service.crear_peticion_y_enviar_a_cola(
                payload=payload,
                endpoint=ENDPOINT_CONFIG_ENVIRONMENT,
                company_id=company_id,
                method=METHOD_PUT,
            )
            return _respuesta_config_faclatam_encolada(
                payload=payload,
                message="Payload enviado a cola (config/environment, PUT).",
                endpoint=ENDPOINT_CONFIG_ENVIRONMENT,
                cola_result=cola_result,
                peticion_id_key="id",
            )
        return _respuesta_config_faclatam_sin_cola(
            payload,
            "Indique company_id o usuario con empresa para enviar a cola.",
            endpoint=ENDPOINT_CONFIG_ENVIRONMENT,
        )


# Campos del body que corresponden al certificado (no a empresa); se excluyen al validar empresa.
_CAMPOS_CERTIFICADO = {
    "archivo",
    "password",
    "subject",
    "issuer",
    "serial",
    "nit_certificado",
    "emitido_para",
    "emitido_por",
    "valido_desde",
    "valido_hasta",
    "tiene_clave_privada",
}


def _request_data_dict_faclatam(request) -> dict:
    if hasattr(request.data, "dict"):
        return request.data.dict()
    return dict(request.data or {})


def _procesar_certificado_opcional_config_inicial_faclatam(
    request, user, result: dict
) -> None:
    data_cert = _request_data_dict_faclatam(request)
    if request.FILES.get("archivo"):
        data_cert["archivo"] = request.FILES["archivo"]
    if not (data_cert.get("archivo") and data_cert.get("password")):
        return
    cert_serializer = SubirCertificadoManualSerializer(data=data_cert)
    cert_serializer.is_valid(raise_exception=True)
    try:
        set_current_user(user)
        cert_result = CertificadoDigitalService.subir_certificado_manual(
            user, cert_serializer.validated_data
        )
        result["certificado"] = cert_result
    except (
        CertificadoEmpresaRequiredError,
        CertificadoNoPerteneceEmpresaError,
        CertificadoCreateError,
    ) as e:
        result["certificado_error"] = e.detail


class ConfiguracionInicialFaclatamView(APIView):
    """Configuración inicial en Faclatam: encola empresa, 3 software, 3 resoluciones de
    pruebas.

    Opcional: enviar certificado en el body (archivo .pfx/.p12 + password) como en el endpoint
    de subir certificado; si se envía, se encola y guarda igual que en habilitacion-dian/certificado/subir/.
    POST: body JSON o multipart (mismos campos que configurar-empresa; opcional archivo + password).
    Requiere usuario con empresa asignada.
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def _data_empresa(self, request):
        """
        Datos para ConfigurarEmpresaFaclatamSerializer, sin campos de certificado.
        """
        data = _request_data_dict_faclatam(request)
        return {k: v for k, v in data.items() if k not in _CAMPOS_CERTIFICADO}

    def post(self, request):
        data_empresa = self._data_empresa(request)
        serializer_empresa = ConfigurarEmpresaFaclatamSerializer(data=data_empresa)
        serializer_empresa.is_valid(raise_exception=True)

        try:
            result = FaclatamService().encolar_setup_completo_faclatam(
                user=request.user,
                validated_data_empresa=serializer_empresa.validated_data,
            )
        except FaclatamValidationError as e:
            return Response(e.detail, status=e.status_code)
        except FaclatamError as e:
            return Response(e.detail, status=e.status_code)

        _procesar_certificado_opcional_config_inicial_faclatam(
            request, request.user, result
        )

        return Response(result, status=status.HTTP_202_ACCEPTED)


class ConsultarCrearResolucionesDianView(APIView):
    """GET: Resoluciones que devuelve la DIAN (numbering-range) y que aún NO están
    creadas en el ERP.

    Cada ítem viene en el formato de la vista de creación de resoluciones
    (tipo_documento y bodega null; el front debe completarlos al crear).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        set_current_user(request.user)
        try:
            result = ResolucionesService.consultar_resoluciones_dian_no_creadas_en_erp(
                request.user,
            )
            return Response(result, status=status.HTTP_200_OK)
        except FaclatamEmpresaRequiredError as e:
            return Response(e.detail, status=e.status_code)
        except ResolucionesValidationError as e:
            return Response(
                e.detail if isinstance(e.detail, dict) else {"message": str(e.detail)},
                status=status.HTTP_400_BAD_REQUEST,
            )


_DEFAULTS_CONFIG_HABILITACION_FACLATAM = {
    CONFIG_HABILITACION_FACTURA_INICIAL: 900000000,
    CONFIG_HABILITACION_NOTA_CREDITO_INICIAL: 1,
    CONFIG_HABILITACION_NOTA_DEBITO_INICIAL: 1,
}


def _lectura_set_e_id_software_habilitacion(using_db: str) -> Tuple[str, str]:
    habilitacion_set_pruebas = ConfiguracionGeneral.get_text(
        CONFIG_KEYSETPRUEBAS_PREFIX, default="", using_db=using_db
    ).strip()
    habilitacion_id_software = ConfiguracionGeneral.get_text(
        "habilitacion_id_software", default="", using_db=using_db
    ).strip()
    return habilitacion_set_pruebas, habilitacion_id_software


def _endpoint_pruebas_habilitacion_con_set(
    endpoint_base: str, habilitacion_set_pruebas: str
) -> str:
    if habilitacion_set_pruebas:
        return f"{endpoint_base}/{habilitacion_set_pruebas}"
    return endpoint_base


def _inicializar_configs_habilitacion_faclatam(using_db: str) -> None:
    for config_key, default_val in _DEFAULTS_CONFIG_HABILITACION_FACLATAM.items():
        ConfiguracionGeneral.objects.using(using_db).get_or_create(
            configuracion=config_key,
            defaults={"valor_numero": default_val},
        )
        ConfiguracionGeneral.objects.using(using_db).filter(
            configuracion=config_key, valor_numero__isnull=True
        ).update(valor_numero=default_val)

    ConfiguracionGeneral.objects.using(using_db).get_or_create(
        configuracion=CONFIG_HABILITACION_REINTENTOS,
        defaults={"valor_numero": 0},
    )
    ConfiguracionGeneral.objects.using(using_db).filter(
        configuracion=CONFIG_HABILITACION_REINTENTOS
    ).update(valor_numero=0)


class PruebasHabilitacionFaclatamView(APIView):
    """POST: Encola la 1.ª factura de pruebas de habilitación (set pruebas en URL).

    Cada callback exitoso encola la siguiente (hasta 8); si una falla, no se encolan las
    restantes. Tras la 8.ª OK se encolan 1 NC y 1 ND desde esa factura. No recibe body;
    la empresa se toma del usuario.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        set_current_user(request.user)
        if not getattr(request.user, "empresa", None) or not request.user.empresa:
            return Response(
                FaclatamEmpresaRequiredError().detail,
                status=status.HTTP_412_PRECONDITION_FAILED,
            )
        company_id = request.user.empresa.id
        using_db = get_company_db_name(company_id) or "default"
        habilitacion_set_pruebas, habilitacion_id_software = (
            _lectura_set_e_id_software_habilitacion(using_db)
        )
        _inicializar_configs_habilitacion_faclatam(using_db)
        endpoint_invoice = _endpoint_pruebas_habilitacion_con_set(
            ENDPOINT_INVOICE, habilitacion_set_pruebas
        )

        try:
            service = FaclatamService()
            restantes = CANTIDAD_FACTURAS_PRUEBAS_HABILITACION - 1
            eventos_siguientes = (
                construir_eventos_siguientes_facturas_pruebas_habilitacion(
                    endpoint_invoice,
                    restantes,
                )
            )
            payload = construir_payload_pruebas_habilitacion_invoice(company_id)
            payload[GENERAR_NC_ND_DESDE_ESTA_SI_EXITO] = True
            r = service.crear_peticion_y_enviar_a_cola(
                payload=payload,
                endpoint=endpoint_invoice,
                company_id=company_id,
                eventos_siguientes=eventos_siguientes,
            )

            return Response(
                {
                    "message": (
                        "Pruebas de habilitación: 1.ª factura encolada. "
                        f"Tras cada éxito se enviará la siguiente (máx. "
                        f"{CANTIDAD_FACTURAS_PRUEBAS_HABILITACION}). "
                        "Si una falla, no se encolan las demás. "
                        "Tras la 8.ª OK se generan NC y ND."
                    ),
                    "habilitacion_set_pruebas": habilitacion_set_pruebas,
                    "habilitacion_id_software": habilitacion_id_software,
                    "facturas": [
                        {
                            "numero": 1,
                            "peticion_id": r.get("id"),
                            "sqs_message_id": r.get("sqs_message_id"),
                            "number": payload.get("number"),
                        }
                    ],
                    "facturas_pendientes_en_cadena": restantes,
                },
                status=status.HTTP_202_ACCEPTED,
            )
        except FaclatamError as e:
            code = getattr(e, "default_code", "FAC_000")
            detail = getattr(e, "detail", None) or str(e)
            return Response(
                _normalizar_detail_error(detail, code),
                status=e.status_code,
            )


class ConfirmarSetPruebasHabilitacionFaclatamView(APIView):
    """POST: Tras validar en DIAN el set de pruebas, el usuario confirma y se encola
    config/environment (producción).

    No se hace automáticamente al terminar NC/ND.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        set_current_user(request.user)
        if not getattr(request.user, "empresa", None) or not request.user.empresa:
            return Response(
                FaclatamEmpresaRequiredError().detail,
                status=status.HTTP_412_PRECONDITION_FAILED,
            )
        company_id = request.user.empresa.id
        if not wizard_habilitacion_origen_es_oceanic(company_id):
            if not empresa_tiene_set_pruebas_habilitacion_completo(company_id):
                return Response(
                    {
                        "message": (
                            "Debe completar las 8 facturas, 1 nota crédito y "
                            "1 nota débito del set de pruebas antes de pasar "
                            "a producción."
                        ),
                        "errors": [
                            {
                                "code": "FAC_PRUEBAS_SET_INCOMPLETO",
                                "message": "Set de pruebas incompleto en Faclatam.",
                            }
                        ],
                    },
                    status=status.HTTP_412_PRECONDITION_FAILED,
                )
        try:
            encolar_config_environment_produccion(company_id)
            return Response(
                {
                    "message": (
                        "Ambiente de producción encolado en Faclatam. "
                        "Revise el historial de peticiones."
                    ),
                },
                status=status.HTTP_202_ACCEPTED,
            )
        except FaclatamError as e:
            code = getattr(e, "default_code", "FAC_000")
            detail = getattr(e, "detail", None) or str(e)
            return Response(
                _normalizar_detail_error(detail, code),
                status=e.status_code,
            )
