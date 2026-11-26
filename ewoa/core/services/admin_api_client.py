"""Cliente HTTP para la API interna de erp-web-admin-back (servicio a servicio).

Consulta planes de suscripción y otros recursos expuestos bajo /api/internal/.
Autenticación: header X-Erp-Service-Token (o Authorization: Bearer) con
ADMIN_SERVICE_TOKEN.
"""

import json
import logging
import os
from typing import List, Literal

import requests
from django.conf import settings

from ewoa.core.errors.admin_api import (
    AdminApiConfigurationError,
    AdminApiInvalidJsonError,
)
from ewoa.core.errors.errores_empresa_comercial import (
    EmpresaComercialValidationError,
    field_errors_desde_admin_api,
)

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 15

ResultadoAsignarPlanPrueba = Literal[
    "asignado", "no_hay_plan_prueba", "ya_tiene", "empresa_no_encontrada", "error"
]


def _get_headers() -> dict:
    """
    Headers para todas las peticiones al admin API.
    """
    token = (
        getattr(settings, "ADMIN_SERVICE_TOKEN", "")
        or os.environ.get("ADMIN_SERVICE_TOKEN")
        or ""
    ).strip()
    if not token:
        logger.warning("[Admin API] ADMIN_SERVICE_TOKEN vacío en erp-back")
    return {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Erp-Service-Token": token,
        "Authorization": f"Bearer {token}",
    }


def _base_url() -> str:
    """
    URL base del admin (sin barra final).
    """
    return (getattr(settings, "ADMIN_API_BASE_URL", "") or "").rstrip("/")


def _admin_api_url(path: str) -> str:
    """Construye URL del admin API.

    path: ruta relativa sin prefijo api/, ej. 'internal/provisioning/status/'
    """
    base = _base_url()
    path = path.lstrip("/")
    if base.endswith("/api"):
        return f"{base}/{path}"
    return f"{base}/api/{path}"


def _response_json(response: requests.Response) -> dict:
    try:
        data = response.json()
    except json.JSONDecodeError as exc:
        snippet = (response.text or "")[:200].replace("\n", " ")
        logger.error(
            "[Admin API] Respuesta no JSON status=%s url=%s body=%r",
            response.status_code,
            response.url,
            snippet,
        )
        raise ValueError(
            f"Admin API respondió {response.status_code} con HTML o texto plano. "
            f"Revise ADMIN_API_BASE_URL ({_base_url()}) y admin-back. "
            f"URL llamada: {response.url}"
        ) from exc
    if isinstance(data, dict):
        return data
    return {"data": data}


def _raise_if_admin_api_error(response: requests.Response) -> None:
    if response.status_code < 400:
        return
    data = _response_json(response)
    message = (
        data.get("error")
        or data.get("detail")
        or f"Error HTTP {response.status_code} desde admin-back"
    )
    if response.status_code == 403:
        message = (
            f"{message}. Revise ADMIN_SERVICE_TOKEN en erp-back y "
            "ERP_SERVICE_TOKEN en admin-back (deben ser idénticos)."
        )
    raise ValueError(str(message))


def list_planes(timeout: int = DEFAULT_TIMEOUT) -> List[dict]:
    """Obtiene la lista de planes de suscripción desde erp-web-admin-back.

    Returns:
        Lista de diccionarios con los datos de cada plan (id, titulo, es_plan_prueba,
        cantidad_usuarios, cantidad_folios_iniciales, precio_mes, etc.).

    Raises:
        ValueError: Si ADMIN_API_BASE_URL o ADMIN_SERVICE_TOKEN no están configurados.
        requests.HTTPError: Si el servidor responde con error (4xx/5xx).
        requests.RequestException: Si hay error de conexión o timeout.
    """
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")
    if not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip():
        raise ValueError("ADMIN_SERVICE_TOKEN no está configurado")

    url = _admin_api_url("internal/planes/")
    headers = _get_headers()

    logger.debug("[Admin API] GET %s", url)
    response = requests.get(url, headers=headers, timeout=timeout)
    response.raise_for_status()

    data = response.json()
    if not isinstance(data, list):
        logger.warning(
            "[Admin API] Respuesta de planes no es una lista: %s", type(data)
        )
        return []
    return data


def cotizar_plan_suscripcion(
    *,
    suscriptor_empresa_id: int,
    plan_id: int,
    modalidad: int,
    promocion_id: int | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict:
    """Cotiza un plan con descuento manual de empresa (HU3) y promoción opcional (HU1).

    POST /api/centro-pagos/plan-suscripcion/cotizar/ en admin-back.

    Returns:
        Dict con valor_base, valor_descuento_empresa, valor_total, etc.

    Raises:
        ValueError: Configuración faltante o error de negocio del admin.
        requests.HTTPError: Error HTTP del admin.
        requests.RequestException: Error de conexión.
    """
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")
    if not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip():
        raise ValueError("ADMIN_SERVICE_TOKEN no está configurado")

    url = _admin_api_url("centro-pagos/plan-suscripcion/cotizar/")
    headers = _get_headers()
    payload = {
        "suscriptor_empresa": suscriptor_empresa_id,
        "plan": plan_id,
        "modalidad": modalidad,
    }
    if promocion_id is not None:
        payload["promocion_id"] = promocion_id

    logger.debug("[Admin API] POST %s payload=%s", url, payload)
    response = requests.post(url, json=payload, headers=headers, timeout=timeout)
    if response.status_code >= 400:
        data = _response_json(response)
        message = (
            data.get("detail")
            or data.get("descuento")
            or data.get("plan")
            or data.get("error")
            or f"Error HTTP {response.status_code} al cotizar plan"
        )
        if isinstance(message, dict):
            first = next(iter(message.values()), None)
            message = first[0] if isinstance(first, list) and first else str(message)
        raise ValueError(str(message))

    body = response.json()
    if isinstance(body, dict) and isinstance(body.get("data"), dict):
        return body["data"]
    if isinstance(body, dict):
        return body
    raise ValueError("Respuesta de cotización de plan no válida")


def asignar_plan_prueba_empresa(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> ResultadoAsignarPlanPrueba:
    """Intenta asignar el plan de pruebas a la empresa en el admin.

    Solo tiene efecto si la empresa no tiene plan asignado y existe un plan de pruebas.

    Returns:
        "asignado": se creó la renovación con plan de pruebas.
        "no_hay_plan_prueba": no existe plan de pruebas configurado en admin.
        "ya_tiene": la empresa ya tiene un plan asignado.
        "empresa_no_encontrada": la empresa no existe en admin.
        "error": error de conexión o respuesta inesperada.
    """
    base = _base_url()
    if not base:
        logger.warning("[Admin API] ADMIN_API_BASE_URL no configurado")
        return "error"
    if not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip():
        logger.warning("[Admin API] ADMIN_SERVICE_TOKEN no configurado")
        return "error"

    url = _admin_api_url(f"internal/empresas/{empresa_id}/asignar-plan-prueba/")
    headers = _get_headers()

    try:
        logger.debug("[Admin API] POST %s", url)
        response = requests.post(url, headers=headers, timeout=timeout)
    except requests.RequestException as e:
        logger.warning(
            "[Admin API] Error al asignar plan prueba empresa %s: %s", empresa_id, e
        )
        return "error"

    if response.status_code == 200:
        return "asignado"
    if response.status_code == 404:
        try:
            data = response.json()
            detail = (data.get("detail") or "").lower()
            if "plan de pruebas" in detail or "plan de prueba" in detail:
                return "no_hay_plan_prueba"
            if "empresa" in detail and "encontrada" in detail:
                return "empresa_no_encontrada"
        except Exception:
            pass
        return "no_hay_plan_prueba"
    if response.status_code == 400:
        return "ya_tiene"
    logger.warning(
        "[Admin API] asignar-plan-prueba empresa %s: status %s",
        empresa_id,
        response.status_code,
    )
    return "error"


ResultadoOnboardingPlan = Literal[
    "ok", "no_hay_plan_prueba", "ya_tiene", "empresa_no_encontrada", "error"
]


def _post_onboarding_plan_internal(
    empresa_id: int, path_suffix: str, timeout: int = DEFAULT_TIMEOUT
) -> ResultadoOnboardingPlan:
    base = _base_url()
    if not base:
        logger.warning("[Admin API] ADMIN_API_BASE_URL no configurado")
        return "error"
    if not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip():
        logger.warning("[Admin API] ADMIN_SERVICE_TOKEN no configurado")
        return "error"

    url = _admin_api_url(
        f"internal/empresas/{empresa_id}/onboarding-plan/{path_suffix}/"
    )
    headers = _get_headers()
    try:
        logger.debug("[Admin API] POST %s", url)
        response = requests.post(url, headers=headers, timeout=timeout)
    except requests.RequestException as e:
        logger.warning(
            "[Admin API] Error onboarding plan (%s) empresa %s: %s",
            path_suffix,
            empresa_id,
            e,
        )
        return "error"

    if response.status_code == 200:
        return "ok"
    if response.status_code == 404:
        try:
            data = response.json()
            detail = (data.get("detail") or "").lower()
            if "plan de pruebas" in detail or "plan de prueba" in detail:
                return "no_hay_plan_prueba"
            if "empresa" in detail and "encontrada" in detail:
                return "empresa_no_encontrada"
        except Exception:
            pass
        return "no_hay_plan_prueba"
    if response.status_code == 400:
        return "ya_tiene"
    logger.warning(
        "[Admin API] onboarding-plan/%s empresa %s: status %s",
        path_suffix,
        empresa_id,
        response.status_code,
    )
    return "error"


def confirmar_onboarding_plan_gratuito(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> ResultadoOnboardingPlan:
    """
    Asigna plan de prueba y marca onboarding resuelto en admin.
    """
    return _post_onboarding_plan_internal(empresa_id, "gratuito", timeout=timeout)


def registrar_onboarding_plan_suscribir(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> ResultadoOnboardingPlan:
    """
    Marca onboarding de plan resuelto (ruta suscripción).
    """
    return _post_onboarding_plan_internal(empresa_id, "suscribir", timeout=timeout)


def get_empresa_whatsapp_cupo(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """Cupo WhatsApp: límite en SuscriptorEmpresa (admin) y consumo en BD tenant.

    GET /api/internal/empresas/<id>/whatsapp-cupo/

    Fallback API (el cupo principal se lee por admin_db en whatsapp_cupo_service).
    """
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/whatsapp-cupo/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning("[Admin API] whatsapp-cupo empresa %s: %s", empresa_id, exc)
        return None


def get_empresa_correo_documento_cupo(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """
    GET /api/internal/empresas/<id>/correo-documento-cupo/
    """
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/correo-documento-cupo/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning(
            "[Admin API] correo-documento-cupo empresa %s: %s", empresa_id, exc
        )
        return None


def get_empresa_consultas_dian_cupo(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """Cupo Consultas DIAN: límite en SuscriptorEmpresa (admin) y consumo en BD tenant.

    GET /api/internal/empresas/<id>/consultas-dian-cupo/
    """
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/consultas-dian-cupo/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning(
            "[Admin API] consultas-dian-cupo empresa %s: %s", empresa_id, exc
        )
        return None


def get_empresa_informe_ia_cupo(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """Cupo análisis IA informes: límite en admin y consumo en BD tenant.

    GET /api/internal/empresas/<id>/informe-ia-cupo/
    """
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/informe-ia-cupo/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning("[Admin API] informe-ia-cupo empresa %s: %s", empresa_id, exc)
        return None


def get_empresa_parametrizacion_agente_limite(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """Tope de interacciones del agente de parametrización inicial.

    GET /api/internal/empresas/<id>/parametrizacion-agente-limite/
    """
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(
        f"internal/empresas/{empresa_id}/parametrizacion-agente-limite/"
    )
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning(
            "[Admin API] parametrizacion-agente empresa %s: %s",
            empresa_id,
            exc,
        )
        return None


def get_empresa_consultas_ia_config(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """OP-002: límite y activación IA desde admin.

    GET /api/internal/empresas/<id>/consultas-ia/
    """
    token = (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    if not _base_url() or not token:
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/consultas-ia/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning("[Admin API] consultas-ia empresa %s: %s", empresa_id, exc)
        return None


def _require_admin_api_configured() -> None:
    if not _base_url():
        raise AdminApiConfigurationError("ADMIN_API_BASE_URL no está configurado")
    if not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip():
        raise AdminApiConfigurationError("ADMIN_SERVICE_TOKEN no está configurado")


def _admin_dict_from_response(response: requests.Response) -> dict:
    try:
        data = response.json()
    except json.JSONDecodeError as exc:
        raise AdminApiInvalidJsonError from exc
    return data if isinstance(data, dict) else {}


def get_empresa_cobro_moneda_config(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """
    Configuración moneda/factura de la empresa (GET internal cobro-moneda).
    """
    _require_admin_api_configured()
    url = _admin_api_url(f"internal/empresas/{empresa_id}/cobro-moneda/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = _admin_dict_from_response(response)
        return data if data else None
    except requests.RequestException as exc:
        logger.warning("[Admin API] cobro-moneda GET empresa %s: %s", empresa_id, exc)
        raise


def get_datos_facturacion_estado(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict:
    _require_admin_api_configured()
    url = _admin_api_url(f"internal/empresas/{empresa_id}/datos-facturacion/")
    response = requests.get(url, headers=_get_headers(), timeout=timeout)
    response.raise_for_status()
    return _admin_dict_from_response(response)


def patch_datos_facturacion(
    empresa_id: int, payload: dict, timeout: int = DEFAULT_TIMEOUT
) -> dict:
    _require_admin_api_configured()
    url = _admin_api_url(f"internal/empresas/{empresa_id}/datos-facturacion/")
    response = requests.patch(
        url, json=payload, headers=_get_headers(), timeout=timeout
    )
    if response.status_code >= 400:
        response.raise_for_status()
    return _admin_dict_from_response(response)


def _payload_consultar_dian_para_admin(payload: dict) -> dict:
    """
    Enriquece body: el front envía tipo_identificacion_id del catálogo tenant.
    """
    from ewoa.common.models.tercero import TipoDeIdentificacion

    out = {
        k: v for k, v in payload.items() if k in ("numero", "tipo_identificacion_id")
    }
    tipo_id = payload.get("tipo_identificacion_id")
    if tipo_id is None:
        return out
    tipo = (
        TipoDeIdentificacion.objects.filter(pk=tipo_id)
        .only("uuid", "codigo_dian")
        .first()
    )
    if tipo is None:
        return out
    out["tipo_identificacion_uuid"] = str(tipo.uuid)
    if tipo.codigo_dian:
        out["tipo_identificacion_codigo_dian"] = tipo.codigo_dian
    return out


def consultar_dian_datos_facturacion(
    empresa_id: int, payload: dict, timeout: int = 60
) -> dict:
    _require_admin_api_configured()
    url = _admin_api_url(
        f"internal/empresas/{empresa_id}/datos-facturacion/consultar-dian/"
    )
    body = _payload_consultar_dian_para_admin(payload)
    response = requests.post(url, json=body, headers=_get_headers(), timeout=timeout)
    response.raise_for_status()
    return _admin_dict_from_response(response)


def patch_empresa_cobro_moneda_config(
    empresa_id: int, payload: dict, timeout: int = DEFAULT_TIMEOUT
) -> dict:
    """
    Actualiza moneda/tipo factura (PATCH internal cobro-moneda).
    """
    _require_admin_api_configured()
    if not payload:
        raise ValueError("payload vacío")

    url = _admin_api_url(f"internal/empresas/{empresa_id}/cobro-moneda/")
    try:
        response = requests.patch(
            url,
            json=payload,
            headers=_get_headers(),
            timeout=timeout,
        )
        if response.status_code >= 400:
            response.raise_for_status()
        return _admin_dict_from_response(response)
    except requests.RequestException as exc:
        logger.warning("[Admin API] cobro-moneda PATCH empresa %s: %s", empresa_id, exc)
        raise


def get_empresa_marketing_cupo(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict | None:
    """Cupo del módulo Servicio al Cliente: límite del plan con override en la empresa
    (admin) y consumo en BD tenant.

    GET /api/internal/empresas/<id>/marketing-cupo/
    """
    if (
        not _base_url()
        or not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    ):
        return None
    url = _admin_api_url(f"internal/empresas/{empresa_id}/marketing-cupo/")
    try:
        response = requests.get(url, headers=_get_headers(), timeout=timeout)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except requests.RequestException as exc:
        logger.warning("[Admin API] marketing-cupo empresa %s: %s", empresa_id, exc)
        return None


def get_provisioning_status(
    provisioning_token: str, timeout: int = DEFAULT_TIMEOUT
) -> dict:
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")
    if not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip():
        raise ValueError("ADMIN_SERVICE_TOKEN no está configurado")

    url = _admin_api_url("internal/provisioning/status/")
    headers = _get_headers()
    logger.debug("[Admin API] GET %s", url)
    response = requests.get(
        url,
        params={"token": provisioning_token},
        headers=headers,
        timeout=timeout,
    )
    _raise_if_admin_api_error(response)
    return _response_json(response)


def complete_provisioning_login(
    provisioning_token: str, timeout: int = DEFAULT_TIMEOUT
) -> dict:
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")
    if not (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip():
        raise ValueError("ADMIN_SERVICE_TOKEN no está configurado")

    url = _admin_api_url("internal/provisioning/complete-login/")
    headers = _get_headers()
    logger.debug("[Admin API] POST %s", url)
    response = requests.post(
        url,
        json={"provisioning_token": provisioning_token},
        headers=headers,
        timeout=timeout,
    )
    _raise_if_admin_api_error(response)
    return _response_json(response)


def retry_provisioning(provisioning_token: str, timeout: int = DEFAULT_TIMEOUT) -> dict:
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")

    url = _admin_api_url("provisioning/retry/")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    response = requests.post(
        url,
        json={"provisioning_token": provisioning_token},
        headers=headers,
        timeout=timeout,
    )
    _raise_if_admin_api_error(response)
    return _response_json(response)


def get_empresa_comercial(empresa_id: int, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """
    GET /api/internal/empresa-comercial/?suscriptor_empresa=<id>
    """
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")

    url = _admin_api_url("internal/empresa-comercial/")
    headers = _get_headers()
    response = requests.get(
        url,
        params={"suscriptor_empresa": empresa_id},
        headers=headers,
        timeout=timeout,
    )
    _raise_if_admin_api_error(response)
    return _response_json(response)


def patch_empresa_comercial(
    empresa_id: int, payload: dict, timeout: int = DEFAULT_TIMEOUT
) -> dict:
    """
    PATCH parcial de datos comerciales de SuscriptorEmpresa en admin-back.
    """
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")
    if not payload:
        raise ValueError("payload vacío")

    url = _admin_api_url("internal/empresa-comercial/")
    headers = _get_headers()
    response = requests.patch(
        url,
        params={"suscriptor_empresa": empresa_id},
        json=payload,
        headers=headers,
        timeout=timeout,
    )
    if response.status_code == 400:
        data = _response_json(response)
        field_errors = field_errors_desde_admin_api(data)
        if field_errors:
            raise EmpresaComercialValidationError(field_errors)
    _raise_if_admin_api_error(response)
    return _response_json(response)


def activar_impresion_directa_gratis_en_admin(
    empresa_id: int, timeout: int = DEFAULT_TIMEOUT
) -> dict:
    """
    Opt-in PrintBridge cuando impresión directa es gratuita en la plataforma.
    """
    base = _base_url()
    if not base:
        raise ValueError("ADMIN_API_BASE_URL no está configurado")

    url = _admin_api_url(
        f"internal/empresas/{int(empresa_id)}/impresion-directa/activar-gratis/"
    )
    headers = _get_headers()
    response = requests.post(url, headers=headers, timeout=timeout)
    if response.status_code == 400:
        data = _response_json(response)
        detail = data.get("detail") or data.get("message")
        if detail:
            raise ValueError(str(detail))
    _raise_if_admin_api_error(response)
    return _response_json(response)
