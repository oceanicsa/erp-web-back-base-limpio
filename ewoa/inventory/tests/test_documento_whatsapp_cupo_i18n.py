"""i18n errores envío WhatsApp documento."""

from django.utils import translation

from ewoa.inventory.errors.errores_documento import DocumentoWhatsappLimiteAgotadoError


def test_mensaje_limite_whatsapp_en_ingles():
    with translation.override("en"):
        exc = DocumentoWhatsappLimiteAgotadoError(limite=10, consumo=10)
    err = exc.detail["errors"][0]
    assert "whatsapp sending limit" in err["message"].lower()
    assert "10/10" in err["message"]
