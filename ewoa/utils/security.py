import re

from django.core.exceptions import ValidationError


def validate_no_xss(value):
    """
    Valida que el texto no contenga XSS
    """
    if not value:
        return value

    # Patrones peligrosos básicos
    dangerous_content = [
        "<script",
        "<iframe",
        "<object",
        "<embed",
        "javascript:",
        "vbscript:",
        "alert(",
        "confirm(",
        "prompt(",
        "eval(",
        "document.cookie",
        "document.write",
        "window.location",
        "location.href",
        "innerHTML",
        "outerHTML",
    ]

    # Patrones de eventos HTML (más específicos)
    event_patterns = [
        r"\bon\w+\s*=",  # onload=, onclick=, onfocus=, etc.
        r"\bon\w+\s*\(",  # onload(, onclick(, etc.
    ]

    value_lower = value.lower()

    # Verificar patrones básicos
    for danger in dangerous_content:
        if danger in value_lower:
            raise ValidationError(
                f"El contenido contiene código potencialmente peligroso: {danger}"
            )

    # Verificar patrones de eventos con regex
    for pattern in event_patterns:
        if re.search(pattern, value_lower):
            raise ValidationError(
                "El contenido contiene eventos HTML potencialmente peligrosos"
            )

    return value
