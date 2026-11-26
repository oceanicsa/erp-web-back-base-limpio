"""
Restricción de tipos de documento por usuario.

Si ``User.solo_tipos_factura_venta_compra`` es True, el usuario solo puede usar
tipos con clase factura de venta (1) o factura de compra (4) en POS,
transacciones e informes.
"""

from __future__ import annotations

from django.db.models import QuerySet

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

_CLASES_FACTURA_VENTA_COMPRA = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
)


def usuario_solo_tipos_factura_venta_compra(user) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return False
    return bool(getattr(user, "solo_tipos_factura_venta_compra", False))


def aplicar_filtro_tipos_documento_usuario(queryset: QuerySet, user) -> QuerySet:
    if not usuario_solo_tipos_factura_venta_compra(user):
        return queryset
    return queryset.filter(clase_documento__in=_CLASES_FACTURA_VENTA_COMPRA)


def validar_tipo_documento_permitido_para_usuario(user, tipo_documento_id: int) -> None:
    if not usuario_solo_tipos_factura_venta_compra(user):
        return

    from ewoa.inventory.errors.errores_documento import (
        DocumentoTipoDocumentoNoPermitidoUsuarioError,
    )
    from ewoa.inventory.models.tipo_documento import TipoDocumento

    clase = (
        TipoDocumento.objects.filter(pk=int(tipo_documento_id))
        .values_list("clase_documento", flat=True)
        .first()
    )
    if clase is None or clase not in _CLASES_FACTURA_VENTA_COMPRA:
        raise DocumentoTipoDocumentoNoPermitidoUsuarioError()


def debe_omitir_restriccion_tipos_documento(request) -> bool:
    """Admin con change_user puede listar sin filtro (p. ej. pantalla de configuración)."""
    if request is None:
        return False
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        return False
    raw = (request.query_params.get("sin_restriccion_usuario") or "").strip().lower()
    if raw not in ("1", "true", "yes", "si", "sí"):
        return False
    return user.has_perm("users.change_user")
