"""Claves de configuración general — contabilidad (tabla configuracion, sección Contabilidad)."""

REPRESENTANTE_LEGAL_NOMBRE = "representante_legal_nombre"
REPRESENTANTE_LEGAL_IDENTIFICACION = "representante_legal_identificacion"
REPRESENTANTE_LEGAL_TARJETA = "representante_legal_tarjeta_profesional"
REPRESENTANTE_LEGAL_FIRMA = "representante_legal_firma"

CONTADOR_NOMBRE = "contador_nombre"
CONTADOR_IDENTIFICACION = "contador_identificacion"
CONTADOR_TARJETA = "contador_tarjeta_profesional"
CONTADOR_FIRMA = "contador_firma"

REVISOR_FISCAL_NOMBRE = "revisor_fiscal_nombre"
REVISOR_FISCAL_IDENTIFICACION = "revisor_fiscal_identificacion"
REVISOR_FISCAL_TARJETA = "revisor_fiscal_tarjeta_profesional"
REVISOR_FISCAL_FIRMA = "revisor_fiscal_firma"

FIRMAS_INFORME_CONTABILIDAD = (
    (
        "representante_legal",
        "Representante legal",
        REPRESENTANTE_LEGAL_NOMBRE,
        REPRESENTANTE_LEGAL_IDENTIFICACION,
        REPRESENTANTE_LEGAL_TARJETA,
        REPRESENTANTE_LEGAL_FIRMA,
    ),
    (
        "contador",
        "Contador",
        CONTADOR_NOMBRE,
        CONTADOR_IDENTIFICACION,
        CONTADOR_TARJETA,
        CONTADOR_FIRMA,
    ),
    (
        "revisor_fiscal",
        "Revisor fiscal",
        REVISOR_FISCAL_NOMBRE,
        REVISOR_FISCAL_IDENTIFICACION,
        REVISOR_FISCAL_TARJETA,
        REVISOR_FISCAL_FIRMA,
    ),
)
