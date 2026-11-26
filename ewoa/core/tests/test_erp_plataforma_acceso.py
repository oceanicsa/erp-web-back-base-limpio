"""
Pruebas bloqueo de ingreso ERP (Redis) y mensajes i18n.
"""

import pytest
from django.core.cache import cache
from django.test import RequestFactory
from django.utils import translation

from ewoa.core.services.erp_plataforma_acceso_service import (
    ERP_PLATAFORMA_ACCESO_CACHE_KEY,
    MENSAJE_ACTUALIZACION_ES,
    bloquear_ingreso_erp,
    desbloquear_ingreso_erp,
    ingreso_erp_esta_bloqueado,
    mensaje_ingreso_bloqueado,
    obtener_estado_acceso_erp,
)


@pytest.fixture(autouse=True)
def _limpiar_cache_acceso():
    cache.delete(ERP_PLATAFORMA_ACCESO_CACHE_KEY)
    yield
    cache.delete(ERP_PLATAFORMA_ACCESO_CACHE_KEY)


@pytest.mark.django_db
def test_ingreso_no_bloqueado_por_defecto():
    assert ingreso_erp_esta_bloqueado() is False


@pytest.mark.django_db
def test_bloquear_y_desbloquear_ingreso():
    from ewoa.core.services.erp_plataforma_acceso_service import (
        obtener_aviso_reingreso,
        registrar_aviso_reingreso_tras_cierre,
    )

    registrar_aviso_reingreso_tras_cierre()
    assert obtener_aviso_reingreso("es")["activo"] is True
    bloquear_ingreso_erp(mensaje="Mensaje ES custom")
    assert ingreso_erp_esta_bloqueado() is True
    estado = obtener_estado_acceso_erp()
    assert estado["ingreso_bloqueado"] is True
    assert estado["mensaje_ingreso"] == "Mensaje ES custom"
    desbloquear_ingreso_erp()
    assert ingreso_erp_esta_bloqueado() is False
    assert obtener_aviso_reingreso("es")["activo"] is False


@pytest.mark.django_db
def test_mensaje_personalizado_en():
    bloquear_ingreso_erp(mensaje="Solo español", mensaje_en="English only")
    assert mensaje_ingreso_bloqueado("en") == "English only"
    assert mensaje_ingreso_bloqueado("es") == "Solo español"


@pytest.mark.django_db
def test_mensaje_default_en_coincide_con_gettext_override():
    bloquear_ingreso_erp(mensaje=MENSAJE_ACTUALIZACION_ES, mensaje_en="")
    with translation.override("en"):
        esperado = translation.gettext(MENSAJE_ACTUALIZACION_ES)
        assert mensaje_ingreso_bloqueado("en") == esperado


@pytest.mark.django_db
def test_request_language_en_desde_accept_language():
    from ewoa.utils.request_language import language_code_from_request

    factory = RequestFactory()
    req = factory.get("/api/auth/login/", HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
    assert language_code_from_request(req) == "en"
    req_es = factory.get("/", HTTP_ACCEPT_LANGUAGE="es-CO,es;q=0.9")
    assert language_code_from_request(req_es) == "es"
