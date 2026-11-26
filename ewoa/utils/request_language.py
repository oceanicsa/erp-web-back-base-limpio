"""
Resolve active UI language from HTTP requests (Accept-Language).
"""

from __future__ import annotations

from django.utils import translation


def language_code_from_request(request) -> str:
    if request is None:
        return "es"
    if not hasattr(request, "COOKIES"):
        return "es"
    raw = translation.get_language_from_request(request, check_path=False)
    if raw and str(raw).lower().startswith("en"):
        return "en"
    return "es"


def translation_override_for_request(request):
    """
    Context manager: activate es/en for PDF, email, and API messages.
    """
    return translation.override(language_code_from_request(request))
