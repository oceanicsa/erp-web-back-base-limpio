"""Serializers para el endpoint de lectura de facturas con IA."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Optional

from rest_framework import serializers

_EXTENSIONES_PERMITIDAS = {"pdf", "jpg", "jpeg", "png", "webp"}
_TAMANO_MAXIMO_MB = 10
_TAMANO_MAXIMO_BYTES = _TAMANO_MAXIMO_MB * 1024 * 1024


class FacturaLecturaInputSerializer(serializers.Serializer):
    archivo = serializers.FileField(
        help_text="Foto (JPG, PNG, WEBP) o PDF de la factura de compra."
    )

    def validate_archivo(self, archivo):
        nombre = (archivo.name or "").lower()
        extension = nombre.rsplit(".", 1)[-1] if "." in nombre else ""

        if extension not in _EXTENSIONES_PERMITIDAS:
            raise serializers.ValidationError(
                f"Formato no soportado. Use: {', '.join(sorted(_EXTENSIONES_PERMITIDAS))}."
            )

        if archivo.size > _TAMANO_MAXIMO_BYTES:
            raise serializers.ValidationError(
                f"El archivo supera el tamaño máximo de {_TAMANO_MAXIMO_MB} MB."
            )

        return archivo


class ItemLecturaSerializer(serializers.Serializer):
    descripcion_factura = serializers.CharField()
    cantidad = serializers.DecimalField(max_digits=18, decimal_places=4)
    valor_unitario = serializers.DecimalField(max_digits=18, decimal_places=4)
    impuesto_porcentaje = serializers.DecimalField(
        max_digits=6, decimal_places=2, allow_null=True
    )
    codigo_proveedor = serializers.CharField(allow_null=True, allow_blank=True)
    estado_homologacion = serializers.ChoiceField(
        choices=["vinculado", "sin_homologar"]
    )
    tipo_linea = serializers.ChoiceField(choices=["producto", "gasto"])
    producto_id = serializers.IntegerField(allow_null=True)
    producto_codigo = serializers.CharField(allow_null=True, allow_blank=True)
    producto_nombre_erp = serializers.CharField(allow_null=True, allow_blank=True)
    gasto_id = serializers.IntegerField(allow_null=True)
    gasto_codigo = serializers.CharField(allow_null=True, allow_blank=True)
    gasto_nombre = serializers.CharField(allow_null=True, allow_blank=True)


class EncabezadoLecturaSerializer(serializers.Serializer):
    proveedor_nombre = serializers.CharField(allow_null=True, allow_blank=True)
    proveedor_nit = serializers.CharField(allow_null=True, allow_blank=True)
    proveedor_telefono = serializers.CharField(allow_null=True, allow_blank=True)
    proveedor_correo = serializers.CharField(allow_null=True, allow_blank=True)
    numero_documento_externo = serializers.CharField(allow_null=True, allow_blank=True)
    fecha = serializers.DateField(
        allow_null=True, format="%Y-%m-%d", input_formats=["%Y-%m-%d"]
    )
    subtotal = serializers.DecimalField(
        max_digits=18, decimal_places=2, allow_null=True
    )
    impuestos = serializers.DecimalField(
        max_digits=18, decimal_places=2, allow_null=True
    )
    total = serializers.DecimalField(max_digits=18, decimal_places=2, allow_null=True)
    observacion = serializers.CharField(allow_null=True, allow_blank=True)
    tercero_id = serializers.IntegerField(allow_null=True)


class CupoLecturaSerializer(serializers.Serializer):
    limite_mensual = serializers.IntegerField()
    consumo_mes = serializers.IntegerField()
    disponibles = serializers.IntegerField()


class FacturaLecturaOutputSerializer(serializers.Serializer):
    encabezado = EncabezadoLecturaSerializer()
    items = ItemLecturaSerializer(many=True)
    cupo = CupoLecturaSerializer()
    advertencias = serializers.ListField(child=serializers.CharField())

    @staticmethod
    def from_resultado(resultado: Any) -> Dict[str, Any]:
        """Serializa un FacturaLecturaResultado a dict listo para la respuesta."""
        enc = resultado.encabezado
        return {
            "encabezado": {
                "proveedor_nombre": enc.proveedor_nombre,
                "proveedor_nit": enc.proveedor_nit,
                "proveedor_telefono": enc.proveedor_telefono,
                "proveedor_correo": enc.proveedor_correo,
                "numero_documento_externo": enc.numero_documento_externo,
                "fecha": enc.fecha,
                "subtotal": str(enc.subtotal) if enc.subtotal is not None else None,
                "impuestos": str(enc.impuestos) if enc.impuestos is not None else None,
                "total": str(enc.total) if enc.total is not None else None,
                "observacion": enc.observacion,
                "tercero_id": enc.tercero_id,
            },
            "items": [
                {
                    "descripcion_factura": it.descripcion_factura,
                    "cantidad": str(it.cantidad),
                    "valor_unitario": str(it.valor_unitario),
                    "impuesto_porcentaje": (
                        str(it.impuesto_porcentaje)
                        if it.impuesto_porcentaje is not None
                        else None
                    ),
                    "codigo_proveedor": it.codigo_proveedor,
                    "estado_homologacion": it.estado_homologacion,
                    "tipo_linea": it.tipo_linea,
                    "producto_id": it.producto_id,
                    "producto_codigo": it.producto_codigo,
                    "producto_nombre_erp": it.producto_nombre_erp,
                    "gasto_id": it.gasto_id,
                    "gasto_codigo": it.gasto_codigo,
                    "gasto_nombre": it.gasto_nombre,
                }
                for it in resultado.items
            ],
            "cupo": {
                "limite_mensual": resultado.cupo.limite_mensual,
                "consumo_mes": resultado.cupo.consumo_mes,
                "disponibles": resultado.cupo.disponibles,
            },
            "advertencias": resultado.advertencias,
        }
