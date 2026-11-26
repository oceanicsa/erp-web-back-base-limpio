"""
Middleware para limpiar y sanitizar mensajes de error antes de enviarlos al cliente.
"""

from django.utils.deprecation import MiddlewareMixin
from rest_framework.response import Response

from ewoa.core.utils.validators import clean_error_response
from ewoa.utils.api_error_sanitizer import (
    is_api_request_path,
    sanitize_api_error_payload,
    should_expose_technical_errors,
    try_sanitize_rendered_json_response,
)


class ErrorCleanupMiddleware(MiddlewareMixin):
    """
    En rutas /api/: limpia ErrorDetail y oculta errores técnicos al usuario final.
    """

    def process_response(self, request, response):
        if response.status_code < 400:
            return response
        if not is_api_request_path(getattr(request, "path", "")):
            return response

        try:
            if isinstance(response, Response):
                is_rendered = getattr(response, "_is_rendered", False)
                if (
                    not is_rendered
                    and hasattr(response, "data")
                    and isinstance(response.data, dict)
                ):
                    cleaned = clean_error_response(response.data)
                    expose = should_expose_technical_errors(request)
                    response.data = sanitize_api_error_payload(
                        cleaned,
                        status_code=response.status_code,
                        expose_technical=expose,
                    )
                return response

            sanitized = try_sanitize_rendered_json_response(response, request=request)
            if sanitized is not None:
                return sanitized
        except (AttributeError, TypeError, ValueError):
            pass

        return response
