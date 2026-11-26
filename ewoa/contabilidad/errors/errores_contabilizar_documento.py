"""Errores del consumidor de contabilización automática (HU-CTB-002 F3)."""


class ContabilizarDocumentoError(Exception):
    """Error base al contabilizar desde evento."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class ContabilizarDocumentoReglaError(ContabilizarDocumentoError):
    """Error de regla de negocio: no reintentar automáticamente."""
