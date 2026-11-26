import logging

from google.cloud import translate_v2 as translate

logger = logging.getLogger(__name__)


def traducir_con_google(texto):
    """Traduce texto usando Google Cloud Translation API oficial"""
    try:
        # Configurar el cliente de Google Cloud Translate
        client = translate.Client()

        # Realizar la traducción
        result = client.translate(
            texto, target_language="es", source_language="en"  # Español  # Inglés
        )

        # Retornar la traducción
        return result["translatedText"]

    except Exception as e:
        logger.error(f"Error traduciendo '{texto}': {e}")
        return texto
