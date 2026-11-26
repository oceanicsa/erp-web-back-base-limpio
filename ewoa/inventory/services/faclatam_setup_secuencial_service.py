"""Encolado secuencial de configuración Faclatam (empresa → software → certificado → environment)."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.company_db_resolver import get_empresa_from_default
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
    ENDPOINT_CONFIG_ENVIRONMENT,
    METHOD_PUT,
)
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.utils.nit_dv import calcular_dv_nit

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

logger = logging.getLogger(__name__)

SETUP_FACLATAM_TIPO = "setup_faclatam"
_CONFIG_EMPRESA_ENDPOINT_RE = re.compile(r"^config/\d+/\d+$")


def es_endpoint_config_empresa_faclatam(endpoint: Optional[str]) -> bool:
    return bool(_CONFIG_EMPRESA_ENDPOINT_RE.match((endpoint or "").strip()))


def es_paso_setup_faclatam(paso: Optional[Dict[str, Any]]) -> bool:
    return isinstance(paso, dict) and paso.get("tipo") == SETUP_FACLATAM_TIPO


def paso_environment_produccion() -> Dict[str, Any]:
    """Paso final: pasar factura, documentos soporte y eventos RADIAN a producción (1)."""
    return {
        "tipo": SETUP_FACLATAM_TIPO,
        "endpoint": ENDPOINT_CONFIG_ENVIRONMENT,
        "payload": {
            "factura_ventas": 1,
            "documentos_soporte": 1,
            "eventos_radian": 1,
        },
        "method": METHOD_PUT,
    }


def construir_pasos_setup_software_y_certificado(
    software_id: str,
    software_pin: str,
    *,
    certificate_b64: Optional[str] = None,
    certificate_password: Optional[str] = None,
    incluir_environment_produccion: bool = True,
) -> List[Dict[str, Any]]:
    """Pasos software (×3) + certificado opcional + environment (opcional)."""
    pasos: List[Dict[str, Any]] = []
    for payload_sw, endpoint_sw in FaclatamService._payloads_endpoints_software(
        software_id, software_pin
    ):
        pasos.append(
            {
                "tipo": SETUP_FACLATAM_TIPO,
                "endpoint": endpoint_sw,
                "payload": payload_sw,
                "method": METHOD_PUT,
            }
        )
    if certificate_b64 and certificate_password is not None:
        pasos.append(
            {
                "tipo": SETUP_FACLATAM_TIPO,
                "endpoint": "config/certificate",
                "payload": {
                    "certificate": certificate_b64,
                    "password": certificate_password,
                },
                "method": METHOD_PUT,
            }
        )
        if incluir_environment_produccion:
            pasos.append(paso_environment_produccion())
    return pasos


def _obtener_token_faclatam_empresa(company_id: int) -> str:
    from ewoa.core.services.company_db_resolver import get_company_db_name

    using_db = get_company_db_name(company_id) or "default"
    return ConfiguracionGeneral.get_text(
        CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX, default="", using_db=using_db
    ).strip()


def limpiar_token_faclatam_empresa(company_id: int) -> None:
    from ewoa.core.services.company_db_resolver import get_company_db_name

    using_db = get_company_db_name(company_id) or "default"
    ConfiguracionGeneral.objects.using(using_db).filter(
        configuracion=CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX
    ).delete()
    logger.info(
        "[FACLATAM_SETUP] Token empresa eliminado company_id=%s db=%s",
        company_id,
        using_db,
    )


def encolar_paso_setup(
    *,
    company_id: int,
    paso: Dict[str, Any],
    pasos_restantes: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    faclatam = FaclatamService()
    return faclatam.crear_peticion_y_enviar_a_cola(
        payload=paso["payload"],
        endpoint=paso["endpoint"],
        company_id=company_id,
        method=paso.get("method", METHOD_PUT),
        eventos_siguientes=pasos_restantes or None,
    )


def encolar_solo_certificado_faclatam(
    company_id: int,
    *,
    certificate_b64: str,
    certificate_password: str,
    incluir_environment_produccion: bool = True,
) -> None:
    """Encola certificado; opcionalmente environment (empresa/software ya en Faclatam)."""
    pasos: List[Dict[str, Any]] = [
        {
            "tipo": SETUP_FACLATAM_TIPO,
            "endpoint": "config/certificate",
            "payload": {
                "certificate": certificate_b64,
                "password": certificate_password,
            },
            "method": METHOD_PUT,
        },
    ]
    if incluir_environment_produccion:
        pasos.append(paso_environment_produccion())
    logger.info(
        "[FACLATAM_SETUP] Encolando certificado%s company_id=%s",
        "+environment" if incluir_environment_produccion else "",
        company_id,
    )
    encolar_paso_setup(
        company_id=company_id,
        paso=pasos[0],
        pasos_restantes=pasos[1:],
    )


def encolar_setup_habilitacion_certificado(
    user: "AbstractUser",
    empresa,
    software_id: str,
    software_pin: str,
    *,
    certificate_b64: str,
    certificate_password: str,
    reconfigurar_faclatam: bool = False,
    incluir_environment_produccion: bool = True,
) -> None:
    """
    Encola configuración Faclatam en orden:
    - Con token (típico al reconfigurar tras certificado previo): software ×3 → certificado → environment.
    - Sin token: empresa → software ×3 → certificado → environment.
    """
    company_id = empresa.id
    pasos_post_empresa = construir_pasos_setup_software_y_certificado(
        software_id,
        software_pin,
        certificate_b64=certificate_b64,
        certificate_password=certificate_password,
        incluir_environment_produccion=incluir_environment_produccion,
    )
    token = _obtener_token_faclatam_empresa(company_id)

    if reconfigurar_faclatam and token:
        logger.info(
            "[FACLATAM_SETUP] Reconfiguración: se conserva token empresa company_id=%s",
            company_id,
        )

    if token:
        logger.info(
            "[FACLATAM_SETUP] Encolando software+certificado (token existente) company_id=%s",
            company_id,
        )
        primer_paso = pasos_post_empresa[0]
        resto = pasos_post_empresa[1:]
        encolar_paso_setup(
            company_id=company_id,
            paso=primer_paso,
            pasos_restantes=resto,
        )
        return

    payload_empresa = FaclatamService.construir_payload_empresa_faclatam(
        validated_data={},
        user=user,
    )
    empresa_default = get_empresa_from_default(company_id)
    nit = (empresa_default.nit or "") if empresa_default else (empresa.nit or "")
    nit_digits = re.sub(r"\D", "", str(nit)) or "0"
    dv = calcular_dv_nit(nit_digits) if nit_digits != "0" else "0"
    endpoint_empresa = f"config/{nit_digits}/{dv}"

    logger.info(
        "[FACLATAM_SETUP] Encolando empresa + cadena (%s pasos) company_id=%s",
        len(pasos_post_empresa),
        company_id,
    )
    faclatam = FaclatamService()
    faclatam.crear_peticion_y_enviar_a_cola(
        payload=payload_empresa,
        endpoint=endpoint_empresa,
        company_id=company_id,
        eventos_siguientes=pasos_post_empresa,
    )


def procesar_setup_faclatam_siguiente(
    peticion,
    *,
    company_id: int,
) -> bool:
    """
    Tras callback exitoso de un paso setup, encola el siguiente de eventos_siguientes.
    Returns True si encoló un paso.
    """
    eventos = getattr(peticion, "eventos_siguientes", None) or []
    if not isinstance(eventos, list) or not eventos:
        return False

    siguiente = eventos[0]
    if not es_paso_setup_faclatam(siguiente):
        return False

    tail = eventos[1:]
    try:
        encolar_paso_setup(
            company_id=company_id,
            paso=siguiente,
            pasos_restantes=tail,
        )
        logger.info(
            "[FACLATAM_SETUP] Paso encolado endpoint=%s company_id=%s (pendientes=%s)",
            siguiente.get("endpoint"),
            company_id,
            len(tail),
        )
        return True
    except Exception as exc:
        logger.exception(
            "[FACLATAM_SETUP] Error al encolar siguiente paso company_id=%s: %s",
            company_id,
            exc,
        )
        return False
