"""Bloqueo de ingreso ERP: estado en Redis (sin tabla en catálogo tenant).

Admin guarda la verdad en su BD y sincroniza vía POST internal acceso-erp/*.
"""

from __future__ import annotations

from django.core.cache import cache
from django.utils import timezone, translation
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

ERP_PLATAFORMA_ACCESO_CACHE_KEY = "erp_web:plataforma_acceso_v1"
ERP_AVISO_REINGRESO_CACHE_KEY = "erp_web:aviso_reingreso_v1"
ERP_AVISO_REINGRESO_TTL = 60 * 60 * 48

ERP_ACTUALIZACION_EN_CURSO_CODE = "ERP_ACTUALIZACION_EN_CURSO"

MENSAJE_ACTUALIZACION_ES = (
    "Estamos realizando una actualización del sistema. "
    "Por favor, intenta ingresar más tarde."
)

DEFAULT_MENSAJE_ACTUALIZACION = _(MENSAJE_ACTUALIZACION_ES)


def _estado_por_defecto() -> dict:
    return {
        "ingreso_bloqueado": False,
        "mensaje_ingreso": MENSAJE_ACTUALIZACION_ES,
        "mensaje_ingreso_en": "",
        "actualizado_en": None,
    }


def _leer_estado() -> dict:
    raw = cache.get(ERP_PLATAFORMA_ACCESO_CACHE_KEY)
    if not isinstance(raw, dict):
        return _estado_por_defecto()
    merged = {**_estado_por_defecto(), **raw}
    return merged


def _guardar_estado(estado: dict) -> dict:
    payload = {
        "ingreso_bloqueado": bool(estado.get("ingreso_bloqueado")),
        "mensaje_ingreso": (estado.get("mensaje_ingreso") or MENSAJE_ACTUALIZACION_ES),
        "mensaje_ingreso_en": estado.get("mensaje_ingreso_en") or "",
        "actualizado_en": timezone.now().isoformat(),
    }
    cache.set(ERP_PLATAFORMA_ACCESO_CACHE_KEY, payload, timeout=None)
    return payload


def obtener_estado_acceso_erp() -> dict:
    return _leer_estado()


def ingreso_erp_esta_bloqueado() -> bool:
    return bool(_leer_estado().get("ingreso_bloqueado"))


def mensaje_ingreso_bloqueado(language_code: str = "es") -> str:
    row = _leer_estado()
    es = (row.get("mensaje_ingreso") or MENSAJE_ACTUALIZACION_ES).strip()
    en = (row.get("mensaje_ingreso_en") or "").strip()

    lang = (language_code or "es").lower()
    if lang.startswith("en"):
        if en:
            return en
        with translation.override("en"):
            return gettext(es)
    return es


def bloquear_ingreso_erp(
    mensaje: str | None = None,
    mensaje_en: str | None = None,
) -> dict:
    estado = _leer_estado()
    estado["ingreso_bloqueado"] = True
    if mensaje and mensaje.strip():
        estado["mensaje_ingreso"] = mensaje.strip()
    if mensaje_en is not None:
        estado["mensaje_ingreso_en"] = mensaje_en.strip()
    saved = _guardar_estado(estado)
    registrar_aviso_reingreso_tras_cierre(mensaje=mensaje, mensaje_en=mensaje_en)
    return saved


def desbloquear_ingreso_erp() -> dict:
    estado = _leer_estado()
    estado["ingreso_bloqueado"] = False
    saved = _guardar_estado(estado)
    limpiar_aviso_reingreso()
    return saved


def registrar_aviso_reingreso_tras_cierre(
    mensaje: str | None = None,
    mensaje_en: str | None = None,
) -> None:
    payload = {
        "mensaje": (mensaje or MENSAJE_ACTUALIZACION_ES).strip(),
        "mensaje_en": (mensaje_en or "").strip(),
        "actualizado_en": timezone.now().isoformat(),
    }
    cache.set(
        ERP_AVISO_REINGRESO_CACHE_KEY,
        payload,
        timeout=ERP_AVISO_REINGRESO_TTL,
    )


def obtener_aviso_reingreso(language_code: str = "es") -> dict:
    bloqueado = ingreso_erp_esta_bloqueado()
    if bloqueado:
        return {
            "activo": True,
            "mensaje": mensaje_ingreso_bloqueado(language_code),
            "ingreso_bloqueado": True,
        }

    raw = cache.get(ERP_AVISO_REINGRESO_CACHE_KEY)
    if not isinstance(raw, dict):
        return {"activo": False, "mensaje": "", "ingreso_bloqueado": False}

    es = (raw.get("mensaje") or MENSAJE_ACTUALIZACION_ES).strip()
    en = (raw.get("mensaje_en") or "").strip()
    lang = (language_code or "es").lower()
    if lang.startswith("en") and en:
        texto = en
    elif lang.startswith("en"):
        with translation.override("en"):
            texto = gettext(es)
    else:
        texto = es
    return {
        "activo": bool(texto),
        "mensaje": texto,
        "ingreso_bloqueado": False,
    }


def limpiar_aviso_reingreso() -> None:
    cache.delete(ERP_AVISO_REINGRESO_CACHE_KEY)


def limpiar_estado_mantenimiento_erp() -> dict:
    """
    Quita bloqueo y aviso informativo en Redis (sincronía con admin).
    """
    desbloquear_ingreso_erp()
    return obtener_estado_acceso_erp()
