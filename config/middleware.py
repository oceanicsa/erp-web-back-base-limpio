"""Middleware para CSRF en subdominios de oceanicunno.com y front en localhost (cross-origin)."""


class DynamicCSRFMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.META.get("HTTP_ORIGIN", "")
        host = request.META.get("HTTP_HOST", "")

        # Verificar si es un dominio de oceanicunno.com
        if (
            origin.endswith(".oceanicunno.com")
            or origin == "http://oceanicunno.com"
            or origin == "https://oceanicunno.com"
            or host.endswith(".oceanicunno.com")
            or host == "oceanicunno.com"
        ):
            setattr(request, "_dont_enforce_csrf_checks", True)
            return self.get_response(request)

        # Front en localhost haciendo peticiones al API (cross-origin): exentar CSRF
        # para que no falle si el navegador no envía la cookie CSRF en la primera petición.
        if origin.startswith("http://localhost") or origin.startswith(
            "http://127.0.0.1"
        ):
            setattr(request, "_dont_enforce_csrf_checks", True)

        return self.get_response(request)
