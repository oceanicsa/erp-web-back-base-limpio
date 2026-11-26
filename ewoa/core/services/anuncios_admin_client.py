"""Cola de anuncios del admin, llamada con el token de servicio."""

import logging

import requests
from django.conf import settings

from ewoa.core.services import admin_api_client as admin_api

logger = logging.getLogger(__name__)


class AnunciosAdminNoDisponible(Exception):
    """El admin no respondió o no está configurado."""


class AnuncioNoEncontrado(Exception):
    """El anuncio ya no existe en el admin."""


def _exigir_config() -> None:
    base = admin_api._base_url()  # pylint: disable=protected-access
    token = (getattr(settings, "ADMIN_SERVICE_TOKEN", "") or "").strip()
    if not base or not token:
        raise AnunciosAdminNoDisponible(
            "ADMIN_API_BASE_URL o ADMIN_SERVICE_TOKEN no está configurado"
        )


def listar_anuncios_pendientes(user_id: int, empresa_id: int) -> list:
    """Activos que este usuario aún no vio en esta empresa."""
    _exigir_config()
    url = admin_api._admin_api_url(  # pylint: disable=protected-access
        "internal/anuncios/pendientes/"
    )
    try:
        response = requests.get(
            url,
            headers=admin_api._get_headers(),  # pylint: disable=protected-access
            params={"user_id": user_id, "empresa_id": empresa_id},
            timeout=admin_api.DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.error("[Anuncios] GET pendientes falló: %s", exc)
        raise AnunciosAdminNoDisponible from exc
    if response.status_code >= 400:
        logger.error(
            "[Anuncios] GET pendientes status=%s",
            response.status_code,
        )
        raise AnunciosAdminNoDisponible
    data = response.json()
    if not isinstance(data, list):
        raise AnunciosAdminNoDisponible
    return data


def marcar_anuncio_visto(anuncio_id: int, user_id: int, empresa_id: int) -> dict:
    """Registra la vista con los ids de la sesión, no los del body del cliente."""
    _exigir_config()
    url = admin_api._admin_api_url(  # pylint: disable=protected-access
        f"internal/anuncios/{anuncio_id}/visto/"
    )
    try:
        response = requests.post(
            url,
            headers=admin_api._get_headers(),  # pylint: disable=protected-access
            json={"user_id": user_id, "empresa_id": empresa_id},
            timeout=admin_api.DEFAULT_TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.error("[Anuncios] POST visto falló: %s", exc)
        raise AnunciosAdminNoDisponible from exc
    if response.status_code == 404:
        raise AnuncioNoEncontrado
    if response.status_code >= 400:
        logger.error("[Anuncios] POST visto status=%s", response.status_code)
        raise AnunciosAdminNoDisponible
    data = response.json()
    if not isinstance(data, dict):
        raise AnunciosAdminNoDisponible
    return data
