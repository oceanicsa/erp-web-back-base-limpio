"""Middleware CSRF y cookies para testing_2 / operaciones — pymesoftware.co y oceanicunno.com."""


def _is_oceanicunno_host(hostname: str) -> bool:
    return hostname == "oceanicunno.com" or hostname.endswith(".oceanicunno.com")


def _is_pymesoftware_host(hostname: str) -> bool:
    return hostname == "pymesoftware.co" or hostname.endswith(".pymesoftware.co")


class DynamicSessionCookieDomainMiddleware:
    """
    Ajusta Domain en Set-Cookie según el Host del API.

    testing.oceanicunno.com y operaciones.oceanicunno.com comparten eTLD+1; la cookie debe
    ser Domain=.oceanicunno.com (mismo patrón que test.py / apiv2). operaciones.pymesoftware.co
    usa Domain=.pymesoftware.co.
    """

    _CSRF_COOKIE_NAMES = frozenset({"test_cookiecsrf", "csrftoken"})

    def __init__(self, get_response):
        self.get_response = get_response

    def _cookie_domain_for_host(self, host: str) -> str | None:
        hostname = host.split(":")[0].lower()
        if _is_oceanicunno_host(hostname):
            return ".oceanicunno.com"
        if _is_pymesoftware_host(hostname):
            return ".pymesoftware.co"
        return None

    def __call__(self, request):
        response = self.get_response(request)
        domain = self._cookie_domain_for_host(request.get_host())
        if not domain:
            return response
        for name in response.cookies:
            if name.startswith("sessionid") or name in self._CSRF_COOKIE_NAMES:
                response.cookies[name]["domain"] = domain
        return response


class DynamicCSRFMiddleware2:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.META.get("HTTP_ORIGIN", "")
        host = request.META.get("HTTP_HOST", "")

        if (
            origin.endswith(".pymesoftware.co")
            or origin == "http://pymesoftware.co"
            or origin == "https://pymesoftware.co"
            or host.endswith(".pymesoftware.co")
            or host == "pymesoftware.co"
        ):
            setattr(request, "_dont_enforce_csrf_checks", True)
            return self.get_response(request)

        if (
            origin.endswith(".oceanicunno.com")
            or origin == "http://oceanicunno.com"
            or origin == "https://oceanicunno.com"
            or host.endswith(".oceanicunno.com")
            or host == "oceanicunno.com"
        ):
            setattr(request, "_dont_enforce_csrf_checks", True)
            return self.get_response(request)

        # Front en localhost / IP del servidor de pruebas
        if origin.startswith("http://localhost") or origin.startswith(
            "http://127.0.0.1"
        ):
            setattr(request, "_dont_enforce_csrf_checks", True)
            return self.get_response(request)

        if origin.startswith("http://18.221.235.122") or host.startswith(
            "18.221.235.122"
        ):
            setattr(request, "_dont_enforce_csrf_checks", True)
            return self.get_response(request)

        # Preview Vite / front por IP nueva del servidor
        if origin.startswith("http://3.140.167.13") or host.startswith("3.140.167.13"):
            setattr(request, "_dont_enforce_csrf_checks", True)

        return self.get_response(request)
