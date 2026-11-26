"""
Rechaza peticiones típicas de escáneres/bots antes del stack pesado de Django.

Pensado para ambientes expuestos (testing) donde bots saturan workers con 404.
"""

from __future__ import annotations

import logging
import re

from django.conf import settings
from django.http import HttpResponseNotFound

logger = logging.getLogger(__name__)

# Rutas que los escáneres suelen probar y este ERP nunca sirve.
_PROBE_PATH_RE = re.compile(
    r"""
    (?:^|/)
    (?:
      \.env(?:/|$|\.)|
      \.git/|
      wp-admin|wp-login|wp-content|wp-includes|
      phpinfo|phpmyadmin|\.php\d*$|
      xampp/|hasura/|phpunit|web\.config|
      secrets/|\.aws/|\.svn/|
      (?:^|/)config/\.env|
      \.(?:bak|old|save|swp|tmp|orig)(?:~)?$|
      (?:asdf|info|iinfo)\.php
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

_PROBE_EXT_RE = re.compile(
    r"\.(?:php|asp|aspx|jsp|cgi)(?:\d|$|[/?#])",
    re.IGNORECASE,
)


def is_probe_request_path(path: str) -> bool:
    if not path or path == "/":
        return False
    normalized = path if path.startswith("/") else f"/{path}"
    if _PROBE_PATH_RE.search(normalized):
        return True
    return bool(_PROBE_EXT_RE.search(normalized))


class ScannerShieldMiddleware:
    """Corta peticiones de sondeo; evita sesión, tenant DB y logs ruidosos."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not getattr(settings, "SCANNER_SHIELD_ENABLED", False):
            return self.get_response(request)

        path = getattr(request, "path", "") or ""
        if not is_probe_request_path(path):
            return self.get_response(request)

        if getattr(settings, "SCANNER_SHIELD_LOG_DROPS", False):
            logger.debug("Scanner shield: %s %s", request.method, path)

        return HttpResponseNotFound()
