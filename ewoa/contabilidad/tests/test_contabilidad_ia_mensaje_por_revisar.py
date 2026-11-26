"""
Tests mensajes cola IA por revisar.
"""

from ewoa.contabilidad.services.contabilidad_ia_mensaje_por_revisar import (
    es_fallo_sin_propuesta_automatica,
    formatear_mensaje_usuario,
    mensaje_desde_fallo_propuesta,
    mensaje_desde_validacion_ia,
    mensaje_umbral_bajo,
    resumen_corto_para_lista,
)
from ewoa.contabilidad.services.contabilidad_ia_validador import (
    ContabilidadIaValidacionError,
)


def test_formatear_incluye_como_corregir():
    texto = formatear_mensaje_usuario(
        "Qué pasó aquí.",
        "Revise el PUC.",
        referencia="FEP SN-1",
    )
    assert "FEP SN-1" in texto
    assert "Qué pasó aquí" in texto
    assert "Qué puede hacer:" in texto
    assert "Revise el PUC" in texto


def test_resumen_corto_omite_bloque_correccion():
    largo = formatear_mensaje_usuario("Fallo IA.", "Ir a por revisar.")
    corto = resumen_corto_para_lista(largo)
    assert "Qué puede hacer" not in corto
    assert "Fallo IA" in corto


def test_mensaje_validacion_ia():
    exc = ContabilidadIaValidacionError(["Cuenta X no permitida"])
    texto = mensaje_desde_validacion_ia(
        exc,
        referencia="FEP SN-1",
        modulo="inventario",
    )
    assert "no puede aceptar" in texto
    assert "Qué puede hacer:" in texto


def test_mensaje_fallo_propuesta_detectable_en_cola():
    exc = RuntimeError("OpenRouter timeout")
    texto = mensaje_desde_fallo_propuesta(
        exc,
        referencia="FEP SN-1",
        modulo="inventario",
    )
    assert es_fallo_sin_propuesta_automatica(texto)
    assert "no se pudo completar" in texto.lower()


def test_mensaje_cupo_y_descuadrado():
    from ewoa.contabilidad.services.contabilidad_ia_mensaje_por_revisar import (
        mensaje_asiento_descuadrado,
        mensaje_cupo_agotado,
    )

    cupo = mensaje_cupo_agotado(referencia="FEP SN-1", modulo="inventario")
    assert "este mes" in cupo.lower()
    assert "Qué puede hacer:" in cupo

    desc = mensaje_asiento_descuadrado(referencia="FEP SN-1", modulo="inventario")
    assert "no coincide" in desc.lower()


def test_mensaje_umbral():
    texto = mensaje_umbral_bajo(
        referencia="RC 01-1",
        confianza_ratio=0.42,
        umbral_pct=70,
        observacion_modelo="Dudoso en IVA",
        modulo="cxc",
    )
    assert "42" in texto
    assert "70" in texto
    assert "Comentario del asistente" in texto
    assert "Dudoso en IVA" in texto
