"""Regla de negocio: Documento Soporte = mismas reglas que Factura de Compra."""

TEXTO_REGLA_DOCUMENTO_SOPORTE = (
    "Documento Soporte: aplica exactamente las mismas reglas contables que "
    "Factura de Compra (misma naturaleza Débito/Crédito y mismas cuentas "
    "parametrizadas en FC). No se parametriza una fila aparte para Documento "
    "Soporte: se hereda automáticamente de Factura Compra. La Nota de Ajuste "
    "de Documento Soporte invierte la naturaleza respecto a Factura Compra, "
    "conservando las mismas cuentas."
)


def regla_documento_soporte() -> dict[str, str | bool]:
    """Payload informativo para pantallas de parametrización (solo lectura)."""
    return {
        "texto": TEXTO_REGLA_DOCUMENTO_SOPORTE,
        "aplica_mismas_reglas_que": "Factura Compra",
        "hereda_cuenta_de": "Factura Compra",
        "parametrizable": False,
        "nota_ajuste_invierte_naturaleza": True,
    }
