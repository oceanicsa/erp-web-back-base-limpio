"""
Paquete de views para el módulo de habilitación DIAN.

Organización:
    _helpers.py              → Funciones utilitarias compartidas
    certificado_camerfirma.py → Solicitud automática de certificado (RPA + Camerfirma)
    resolucion_manual.py     → Guardar resolución ingresada manualmente
    resolucion_automatica.py → Consultar resoluciones vía RPA (4 casos)
    estado_wizard.py         → Estado del wizard de habilitación (stub)

Todos los símbolos públicos se re-exportan aquí para mantener
compatibilidad con los imports existentes:
    from ewoa.core.views.habilitacion_dian import ConsultarResolucionesView, ...
"""

# Helpers (usados por tests y por certificado_digital.py)
from ewoa.core.views.habilitacion_dian._helpers import (  # noqa: F401
    _error,
    _get_empresa,
    _normalizar_nit,
    _normalizar_texto,
    validar_certificado_contra_empresa,
)

# Views
from ewoa.core.views.habilitacion_dian.certificado_camerfirma import (  # noqa: F401
    SolicitarCertificadoCamerfirmaView,
)
from ewoa.core.views.habilitacion_dian.credencial_dian import (  # noqa: F401
    CredencialDianHabilitacionView,
)
from ewoa.core.views.habilitacion_dian.estado_wizard import (  # noqa: F401
    EstadoWizardView,
)
from ewoa.core.views.habilitacion_dian.resolucion_automatica import (  # noqa: F401
    ConsultarResolucionesView,
)
from ewoa.core.views.habilitacion_dian.resolucion_crear import (  # noqa: F401
    CrearResolucionView,
)
from ewoa.core.views.habilitacion_dian.resolucion_manual import (  # noqa: F401
    GuardarResolucionManualView,
)
from ewoa.core.views.habilitacion_dian.resolucion_pdf import (  # noqa: F401
    ExtraerResolucionPdfView,
)
from ewoa.core.views.habilitacion_dian.set_pruebas_rpa import (  # noqa: F401
    ConfigurarSetPruebasView,
)
from ewoa.core.views.habilitacion_dian.software_oceanic import (  # noqa: F401
    SoftwareOceanicView,
)
