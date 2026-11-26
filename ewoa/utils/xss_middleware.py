#!/usr/bin/env python3
"""
Middleware de protección contra XSS
"""
from django.utils.deprecation import MiddlewareMixin

from .security import validate_no_xss


class XSSProtectionMiddleware(MiddlewareMixin):
    """
    Middleware que protege contra ataques XSS
    """

    def process_request(self, request):
        """
        Valida parámetros de request contra XSS
        """
        # Verificar parámetros GET
        for key, value in request.GET.items():
            if isinstance(value, str) and len(value) > 0:
                try:
                    validate_no_xss(value)
                except Exception:
                    return self._create_xss_error_response()

        if request.method in ["POST", "PUT", "PATCH"]:
            # Leer el body raw para capturar JSON
            try:
                import json

                body = request.body.decode("utf-8")

                if body:
                    try:
                        json_data = json.loads(body)
                        # Validar datos JSON
                        for key, value in json_data.items():
                            if isinstance(value, str) and len(value) > 0:
                                try:
                                    validate_no_xss(value)
                                except Exception:
                                    return self._create_xss_error_response()
                    except json.JSONDecodeError:
                        # Si no es JSON, validar como texto plano
                        try:
                            validate_no_xss(body)
                        except Exception:
                            return self._create_xss_error_response()
            except Exception:
                pass

            # Obtener datos del body (POST, PUT, PATCH) - método original como fallback
            if hasattr(request, "data") and request.data:
                # Para DRF (Django REST Framework)
                for key, value in request.data.items():
                    if isinstance(value, str) and len(value) > 0:
                        try:
                            validate_no_xss(value)
                        except Exception:
                            return self._create_xss_error_response()
            else:
                # Para formularios tradicionales (POST)
                for key, value in request.POST.items():
                    if isinstance(value, str) and len(value) > 0:
                        try:
                            validate_no_xss(value)
                        except Exception:
                            return self._create_xss_error_response()

        return None

    def _create_xss_error_response(self):
        """
        Crea una respuesta de error 400 para XSS detectado
        """
        from django.http import JsonResponse

        error_data = {
            "message": "Codigo Malicioso",
            "errors": [
                {
                    "code": "XSS",
                    "message": "No se permite ingresar codigo malicioso",
                    "solution": "Proporcione valores correctos",
                    "field": "campo",
                }
            ],
        }

        return JsonResponse(error_data, status=400)

    def process_response(self, request, response):
        """
        Agrega headers de seguridad a la respuesta
        """
        # Headers de protección XSS
        response["X-XSS-Protection"] = "1; mode=block"
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Frame-Options"] = "DENY"

        # Content Security Policy
        csp_parts = [
            "default-src 'self'",
            "script-src 'self' 'unsafe-inline'",  # Necesario para admin
            "style-src 'self' 'unsafe-inline'",  # Necesario para admin
            "img-src 'self' data: https:",
            "font-src 'self'",
            "connect-src 'self'",
            "frame-ancestors 'none'",
        ]
        response["Content-Security-Policy"] = "; ".join(csp_parts)

        return response
