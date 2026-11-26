"""Serializers — configuración correo factura compra."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rest_framework import serializers

from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.correo_factura_compra import (
    CorreoFacturaCompraConfig,
    CorreoFacturaCompraLog,
    TipoConexionCorreoChoices,
)
from ewoa.inventory.services.correo_factura_compra.audit_mensajes import (
    resolver_detalle_log,
)

if TYPE_CHECKING:
    from ewoa.inventory.models.documentos import Documento


def resolver_bodega_documento_referencia(doc: Documento) -> str:
    """Bodega del documento: ítems existentes o bodega activa con mismo prefijo."""
    items_cache = getattr(doc, "_prefetched_objects_cache", {})
    items = items_cache.get("documentos_items")
    if items is not None:
        for item in items:
            bodega = getattr(item, "bodega", None)
            if bodega and getattr(bodega, "descripcion", ""):
                return bodega.descripcion
    else:
        first_item = (
            doc.documentos_items.select_related("bodega")
            .order_by("numero_item")
            .first()
        )
        if first_item and first_item.bodega:
            return first_item.bodega.descripcion or ""

    if doc.prefijo:
        bodega = Bodega.objects.filter(prefijo=doc.prefijo, activo=True).first()
        if bodega:
            return bodega.descripcion or ""

    return ""


class CorreoFacturaCompraConfigSerializer(serializers.ModelSerializer):
    tiene_credenciales = serializers.SerializerMethodField()

    class Meta:
        model = CorreoFacturaCompraConfig
        fields = (
            "id",
            "tipo_conexion",
            "email",
            "activo",
            "imap_host",
            "imap_port",
            "imap_use_ssl",
            "tipo_documento_id",
            "estado_conexion",
            "ultimo_error",
            "ultima_sincronizacion_at",
            "tiene_credenciales",
        )
        read_only_fields = (
            "id",
            "estado_conexion",
            "ultimo_error",
            "ultima_sincronizacion_at",
            "tiene_credenciales",
        )

    def get_tiene_credenciales(self, obj) -> bool:
        return bool(obj.credenciales_cifradas)


class CorreoFacturaImapInputSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    imap_host = serializers.CharField(required=False, default="imap.gmail.com")
    imap_port = serializers.IntegerField(required=False, default=993)
    imap_use_ssl = serializers.BooleanField(required=False, default=True)
    tipo_documento_id = serializers.IntegerField(required=False, allow_null=True)

    def validate_imap_use_ssl(self, value: bool) -> bool:
        if not value:
            raise serializers.ValidationError("La conexión IMAP debe usar SSL/TLS.")
        return value


class CorreoFacturaOAuthCallbackSerializer(serializers.Serializer):
    code = serializers.CharField()
    state = serializers.CharField()
    provider = serializers.ChoiceField(
        choices=("gmail", "outlook"),
        required=False,
    )
    tipo_documento_id = serializers.IntegerField(required=False, allow_null=True)


class ConfirmarClasificacionCompraSerializer(serializers.Serializer):
    documento_id = serializers.IntegerField(min_value=1)
    modo_detalle = serializers.IntegerField(min_value=1, max_value=2)


class CorreoFacturaDocumentoReferenciaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    tipo_codigo = serializers.CharField()
    tipo_descripcion = serializers.CharField()
    prefijo = serializers.CharField()
    numero_documento = serializers.IntegerField()
    documento_externo = serializers.CharField()
    fecha = serializers.DateField()
    bodega = serializers.CharField()
    proveedor = serializers.CharField()


class CorreoFacturaCompraLogSerializer(serializers.ModelSerializer):
    detalle = serializers.SerializerMethodField()
    documento_referencia = serializers.SerializerMethodField()

    class Meta:
        model = CorreoFacturaCompraLog
        fields = (
            "id",
            "message_id",
            "remitente",
            "asunto",
            "fecha_correo",
            "estado",
            "motivo_descarte",
            "error_detalle",
            "detalle",
            "documento_id",
            "documento_referencia",
            "adjunto_nombre",
            "adjunto_tipo",
            "created_at",
        )

    def get_detalle(self, obj: CorreoFacturaCompraLog) -> str:
        return resolver_detalle_log(obj)

    def get_documento_referencia(self, obj: CorreoFacturaCompraLog):
        doc = getattr(obj, "documento", None)
        if not doc:
            return None

        bodega_nombre = resolver_bodega_documento_referencia(doc)

        tipo = doc.tipo_de_documento
        tercero = doc.tercero
        return {
            "id": doc.id,
            "tipo_codigo": getattr(tipo, "codigo", "") or "",
            "tipo_descripcion": getattr(tipo, "descripcion", "") or "",
            "prefijo": doc.prefijo or "",
            "numero_documento": doc.numero_documento,
            "documento_externo": doc.documento_externo or "",
            "fecha": doc.fecha,
            "bodega": bodega_nombre,
            "proveedor": getattr(tercero, "descripcion", "") or "",
        }
