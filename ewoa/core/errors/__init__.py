"""
Errores personalizados del módulo core.
"""

from ewoa.core.errors.errores_certificado import (
    CertificadoCreateError,
    CertificadoEmpresaRequiredError,
    CertificadoError,
    CertificadoNoPerteneceEmpresaError,
)

__all__ = [
    "CertificadoError",
    "CertificadoEmpresaRequiredError",
    "CertificadoNoPerteneceEmpresaError",
    "CertificadoCreateError",
]
