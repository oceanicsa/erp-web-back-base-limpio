"""Errores del módulo Separados."""

from decimal import Decimal

from django.utils.translation import gettext as _
from rest_framework import status

from ewoa.inventory.errors.errores_documento_item import DocumentoItemCreateError


class SeparadoInventarioInsuficienteError(DocumentoItemCreateError):
    def __init__(self, disponible: Decimal):
        super().__init__(
            mensaje=_(
                "No hay existencia disponible para separar "
                "(disponible = físico − comprometido: %(disponible)s)."
            )
            % {"disponible": disponible},
            solucion=_(
                "Reduzca la cantidad, libere otros separados o reabastezca "
                "la bodega."
            ),
        )


class SeparadoEstadoInvalidoError(Exception):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, mensaje: str):
        self.mensaje = mensaje
        super().__init__(mensaje)
