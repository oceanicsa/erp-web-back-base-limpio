"""Intención del usuario sin signos de interrogación."""

from ewoa.soporte_ia.services.intent_usuario_service import preparar_mensaje_usuario


def test_coloquial_sin_signo_interrogacion():
    busqueda, nota = preparar_mensaje_usuario("como creo un tercero")
    assert busqueda.endswith("?")
    assert "coloquial" in nota.lower()


def test_pregunta_formal_se_mantiene():
    texto = "¿Dónde configuro productos?"
    busqueda, _ = preparar_mensaje_usuario(texto)
    assert busqueda == texto
