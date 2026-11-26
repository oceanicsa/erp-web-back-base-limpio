"""
Consulta Software ID / PIN en servidores ConsultarFEL (Oceanic legacy).
"""

import logging
import re
from typing import Any, Dict, List, Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def _normalizar_nit(valor: str) -> str:
    if not valor:
        return ""
    limpio = re.sub(r"[.\s]", "", valor.strip())
    limpio = re.sub(r"-\d$", "", limpio)
    return limpio.replace("-", "")

ENDPOINT_SOFTWARE_FACTURACION = "consultarfel/api/software-facturacion.php"
DEFAULT_TIMEOUT_SEG = 20


class ConsultaFelOceanicError(Exception):
    """No se pudo obtener software desde ningún ConsultarFEL."""

    def __init__(self, message: str, detalle: Optional[str] = None):
        super().__init__(message)
        self.detalle = detalle


def _base_urls_consultarfel() -> List[str]:
    urls = list(getattr(settings, "CONSULTAR_FEL_BASE_URLS", None) or [])
    return [u.rstrip("/") for u in urls if u and str(u).strip()]


def _token_consulta_fel() -> str:
    return (getattr(settings, "ERP_UNNO_TOKEN", None) or "").strip()


def consultar_software_facturacion_por_nit(
    nit: str,
    *,
    base_urls: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Intenta cada URL ConsultarFEL hasta obtener success=true.

    Returns:
        dict con nit, software_id, pin, consultarfel_base, mensaje.
    """
    nit_norm = _normalizar_nit(nit)
    if not nit_norm:
        raise ConsultaFelOceanicError("NIT de empresa inválido o vacío")

    token = _token_consulta_fel()
    if not token:
        raise ConsultaFelOceanicError(
            "ERP_UNNO_TOKEN no configurado en el servidor ERP"
        )

    urls = base_urls or _base_urls_consultarfel()
    if not urls:
        raise ConsultaFelOceanicError(
            "CONSULTAR_FEL_BASE_URLS no configurado en el servidor ERP"
        )

    ultimo_mensaje = ""
    errores: List[str] = []

    for base in urls:
        url = f"{base}/{ENDPOINT_SOFTWARE_FACTURACION}"
        try:
            resp = requests.get(
                url,
                params={"nit": nit_norm, "token": token},
                timeout=DEFAULT_TIMEOUT_SEG,
            )
        except requests.RequestException as exc:
            msg = f"{base}: error de red ({exc})"
            logger.warning("[consulta-fel] %s", msg)
            errores.append(msg)
            continue

        if resp.status_code != 200:
            msg = f"{base}: HTTP {resp.status_code}"
            logger.warning("[consulta-fel] %s", msg)
            errores.append(msg)
            continue

        try:
            data = resp.json()
        except ValueError:
            msg = f"{base}: respuesta no JSON"
            logger.warning("[consulta-fel] %s", msg)
            errores.append(msg)
            continue

        if data.get("success"):
            software_id = (data.get("software_id") or "").strip()
            pin = (data.get("pin") or "").strip()
            if not software_id or not pin:
                ultimo_mensaje = data.get("mensaje") or "Software incompleto"
                continue
            return {
                "nit": data.get("nit") or nit_norm,
                "software_id": software_id,
                "pin": pin,
                "mensaje": data.get("mensaje") or "ok",
                "consultarfel_base": base,
            }

        ultimo_mensaje = data.get("mensaje") or "Empresa no encontrada"
        logger.info(
            "[consulta-fel] %s sin datos para NIT %s: %s",
            base,
            nit_norm,
            ultimo_mensaje,
        )

    detalle = "; ".join(errores) if errores else ultimo_mensaje
    raise ConsultaFelOceanicError(
        f"No se encontró software de facturación Oceanic para el NIT {nit_norm}",
        detalle=detalle,
    )
