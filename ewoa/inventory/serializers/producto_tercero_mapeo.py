"""Serializers — mapeo producto ↔ código proveedor."""

from rest_framework import serializers

from ewoa.inventory.models.producto_tercero_mapeo import ProductoTerceroMapeo


class ProductoTerceroMapeoSerializer(serializers.ModelSerializer):
    producto_codigo = serializers.CharField(source="producto.codigo", read_only=True)
    producto_descripcion = serializers.CharField(
        source="producto.descripcion", read_only=True
    )
    tercero_identificacion = serializers.CharField(
        source="tercero.identificacion", read_only=True
    )

    class Meta:
        model = ProductoTerceroMapeo
        fields = [
            "id",
            "tercero",
            "tercero_identificacion",
            "codigo_producto_proveedor",
            "producto",
            "producto_codigo",
            "producto_descripcion",
            "activo",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]


class ProductoTerceroMapeoWriteSerializer(serializers.Serializer):
    tercero_id = serializers.IntegerField(required=False)
    tercero = serializers.IntegerField(required=False)
    codigo_producto_proveedor = serializers.CharField(required=False, max_length=250)
    producto_id = serializers.IntegerField(required=False)
    producto = serializers.IntegerField(required=False)
    activo = serializers.BooleanField(required=False, default=True)

    def _resolver_id(self, attrs: dict, campo_id: str, campo_alias: str) -> int:
        valor = attrs.get(campo_id)
        if valor is None:
            valor = attrs.get(campo_alias)
        if valor is None and self.initial_data:
            valor = self.initial_data.get(campo_id)
            if valor is None:
                valor = self.initial_data.get(campo_alias)
        if valor in (None, ""):
            raise serializers.ValidationError(
                {campo_id: f"Debe indicar {campo_id} o {campo_alias}."}
            )
        try:
            return int(valor)
        except (TypeError, ValueError) as exc:
            raise serializers.ValidationError(
                {campo_id: "Debe ser un entero válido."}
            ) from exc

    def validate(self, attrs):
        attrs = dict(attrs)
        partial = bool(getattr(self, "partial", False))

        if not partial or "tercero_id" in attrs or "tercero" in self.initial_data:
            attrs["tercero_id"] = self._resolver_id(attrs, "tercero_id", "tercero")
        if not partial or "producto_id" in attrs or "producto" in self.initial_data:
            attrs["producto_id"] = self._resolver_id(attrs, "producto_id", "producto")

        codigo = attrs.get("codigo_producto_proveedor")
        if codigo is None and not partial:
            codigo = self.initial_data.get("codigo_producto_proveedor")
        if not partial and (codigo is None or str(codigo).strip() == ""):
            raise serializers.ValidationError(
                {"codigo_producto_proveedor": "Este campo es obligatorio."}
            )
        if codigo is not None:
            attrs["codigo_producto_proveedor"] = str(codigo).strip()

        attrs.pop("tercero", None)
        attrs.pop("producto", None)
        return attrs
