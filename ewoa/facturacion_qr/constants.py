"""
Constantes tienda virtual / catálogo QR.
"""

from django.db import models


class ModoPublicacionChoices(models.TextChoices):
    DESACTIVADO = "desactivado", "Desactivado"
    CATALOGO = "catalogo", "Catálogo virtual"
    TIENDA = "tienda", "Venta por tienda virtual"


class CampoOpcionalFormularioChoices(models.TextChoices):
    DIRECCION = "direccion", "Dirección"
    TELEFONO_FIJO = "telefono_fijo", "Teléfono fijo"
    FECHA_NACIMIENTO = "fecha_nacimiento", "Fecha de nacimiento"
    OBSERVACION_PEDIDO = "observacion_pedido", "Observación del pedido"


CAMPOS_OPCIONALES_VALIDOS = frozenset(c.value for c in CampoOpcionalFormularioChoices)

# Ruta pública PWA (front); el token se obtiene vía bootstrap con sig.
ENTRADA_PATH_TEMPLATE = "/tv/entrar?sig={sig}"

# OrigenChoices.TIENDA_VIRTUAL en inventory (documentos pagados tienda virtual).
ORIGEN_TIENDA_VIRTUAL = 7
