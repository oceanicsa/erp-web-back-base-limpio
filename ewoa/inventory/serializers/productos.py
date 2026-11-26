from collections import defaultdict
from decimal import Decimal
from typing import Any, Dict, Iterable

from rest_framework import serializers

from ewoa.core.api.serializers import BaseDisplaySerializer
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.serializers.unidad_medida import UnidadDeMedidaDisplaySerializer
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.productos import (
    KitComponente,
    PapProducto,
    PapProductoEtiqueta,
    PapProductoPrecio,
    PrecioEtiqueta,
    Producto,
    ProductoCodigoBarra,
    ProductoPrecio,
)
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaTarifa,
    DianTarifaInc,
    DianTarifaIva,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.serializers.grupo import (
    GrupoDisplaySerializer,
    SubgrupoDisplaySerializer,
)
from ewoa.inventory.serializers.producto_etiqueta import (
    ProductoEtiquetaDisplaySerializer,
)
from ewoa.inventory.serializers.tasa_impuestos import (
    DianIcuiTarifaDisplaySerializer,
    DianTarifaIncDisplaySerializer,
    DianTarifaIvaDisplaySerializer,
)
from ewoa.inventory.serializers.tipo_inventario import TipoDeInventarioDisplaySerializer
from ewoa.inventory.services.producto_codigo_barra_helpers import (
    ProductoCodigoBarraHelpers,
)
from ewoa.inventory.services.producto_precio_helpers import ProductoPrecioHelpers
from ewoa.inventory.utils.s3_productos import get_producto_foto_presigned_url


class ProductoDisplaySerializer(BaseDisplaySerializer):
    codigo = serializers.CharField(read_only=True)

    class Meta(BaseDisplaySerializer.Meta):
        model = Producto
        fields = ["value", "display_name", "codigo"]


class ProductoSerializer(serializers.ModelSerializer):
    costo_ultimo = serializers.DecimalField(
        max_digits=12,
        decimal_places=4,
        required=False,
        allow_null=True,
        validators=[],
    )
    contenido_mililitros = serializers.DecimalField(
        max_digits=6,
        decimal_places=2,
        required=False,
        allow_null=True,
        validators=[],
    )
    # Campos opcionales (ForeignKeys)
    unidad_medida = serializers.PrimaryKeyRelatedField(
        queryset=UnidadDeMedida.objects.all(),
        required=False,
        allow_null=True,
    )
    grupo = serializers.PrimaryKeyRelatedField(
        queryset=Grupo.objects.all(),
        required=False,
        allow_null=True,
    )
    subgrupo = serializers.PrimaryKeyRelatedField(
        queryset=Subgrupo.objects.all(),
        required=False,
        allow_null=True,
    )
    tipo_inventario = serializers.PrimaryKeyRelatedField(
        queryset=TipoDeInventario.objects.all(),
        required=False,
        allow_null=True,
    )
    tarifa_iva = serializers.PrimaryKeyRelatedField(
        queryset=DianTarifaIva.objects.all(),
        required=True,
        allow_null=False,
    )
    tarifa_inc = serializers.PrimaryKeyRelatedField(
        queryset=DianTarifaInc.objects.all(),
        required=False,
        allow_null=True,
    )
    tarifa_ibua = serializers.PrimaryKeyRelatedField(
        queryset=DianIbuaTarifa.objects.all(),
        required=False,
        allow_null=True,
    )
    # Sin UniqueValidator: create_producto remapea códigos ocupados al siguiente libre.
    codigo = serializers.CharField(
        required=False, allow_blank=True, max_length=100, default=""
    )

    class Meta:
        model = Producto
        fields = "__all__"
        extra_kwargs = {
            "codigo": {"required": False, "allow_blank": True},
            "descripcion": {"required": True},
            "activo": {"required": True},
            "maneja_existencias": {"required": True},
            "usar_en_facturacion": {"required": True},
        }

    _FK_BLANK_TO_NULL = (
        "unidad_medida",
        "grupo",
        "subgrupo",
        "tipo_inventario",
        "tarifa_inc",
        "tarifa_ibua",
        "tipo_impuesto_licor",
    )

    def to_internal_value(self, data):
        # Front a veces envía "" en FKs opcionales; Django espera null/número.
        if hasattr(data, "copy"):
            data = data.copy()
        else:
            data = dict(data)
        for campo in self._FK_BLANK_TO_NULL:
            if data.get(campo) == "":
                data[campo] = None
        return super().to_internal_value(data)

    def validate_costo_ultimo(self, value):
        """Valida que costo_ultimo sea un valor positivo"""
        if value is not None and value < Decimal("0"):
            raise serializers.ValidationError(
                "El costo último debe ser un valor positivo o cero."
            )
        return value

    def validate_contenido_mililitros(self, value):
        """Valida que contenido_mililitros sea un valor positivo"""
        if value is not None and value < Decimal("0"):
            raise serializers.ValidationError(
                "El contenido en mililitros debe ser un valor positivo o cero."
            )
        return value

    def validate_costo_adicional(self, value):
        if value is not None and value < Decimal("0"):
            raise serializers.ValidationError(
                "El costo adicional debe ser un valor positivo o cero."
            )
        return value


class ProductoReadSerializer(serializers.ModelSerializer):
    unidad_medida = UnidadDeMedidaDisplaySerializer()
    grupo = GrupoDisplaySerializer()
    subgrupo = SubgrupoDisplaySerializer()
    tipo_inventario = TipoDeInventarioDisplaySerializer(allow_null=True)
    tarifa_iva = DianTarifaIvaDisplaySerializer()
    tarifa_inc = DianTarifaIncDisplaySerializer()
    tarifa_ibua = DianIcuiTarifaDisplaySerializer()
    etiquetas = ProductoEtiquetaDisplaySerializer(many=True)
    precios = serializers.SerializerMethodField()
    codigos_de_barra = serializers.SerializerMethodField()
    foto_url = serializers.SerializerMethodField()

    class Meta:
        model = Producto
        fields = "__all__"

    def get_precios(self, obj):
        """Obtener precios del producto"""
        request = self.context.get("request")
        user = self.context.get("user")
        if user is None and request is not None:
            user = getattr(request, "user", None)
        if user is not None and not ProductoPrecioHelpers.user_can_view_precios(user):
            return []
        etiquetas_map = self.context.get("precio_etiquetas_map")
        if etiquetas_map is None:
            from ewoa.inventory.models.productos import PrecioEtiqueta

            etiquetas_map = {
                e.numero_precio: e.etiqueta for e in PrecioEtiqueta.objects.all()
            }
            self.context["precio_etiquetas_map"] = etiquetas_map
        return ProductoPrecioHelpers.get_precios(obj, etiquetas_map=etiquetas_map)

    def get_codigos_de_barra(self, obj):
        """Obtener códigos de barras del producto"""
        return ProductoCodigoBarraHelpers.get_codigos_barra(obj)

    def get_foto_url(self, obj):
        """URL firmada para mostrar la foto cuando `foto` guarda key S3."""
        return get_producto_foto_presigned_url(getattr(obj, "foto", None))


class PrecioEtiquetaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrecioEtiqueta
        fields = "__all__"


class PrecioEtiquetaDisplaySerializer(serializers.ModelSerializer):
    class Meta:
        model = PrecioEtiqueta
        fields = "__all__"


class ProductoPrecioSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductoPrecio
        fields = "__all__"


class ProductoPrecioReadSerializer(serializers.ModelSerializer):
    producto = ProductoDisplaySerializer()

    class Meta:
        model = ProductoPrecio
        fields = "__all__"

    def get_producto(self, instance):
        return ProductoDisplaySerializer(instance.producto).data


class PapProductoPrecioSerializer(serializers.ModelSerializer):
    class Meta:
        model = PapProductoPrecio
        fields = ["numero_precio", "precio"]


class PapProductoEtiquetaSerializer(serializers.ModelSerializer):
    class Meta:
        model = PapProductoEtiqueta
        fields = ["etiqueta"]


def build_pap_producto_context(ids: Iterable[int]) -> Dict[str, Any]:
    """Mapas batch de precios/etiquetas de papelera (listado y detalle)."""
    ids = [i for i in ids if i is not None]
    precios_map: dict = defaultdict(list)
    etiquetas_map: dict = defaultdict(list)
    if ids:
        for p in PapProductoPrecio.objects.filter(producto__in=ids).order_by(
            "numero_precio"
        ):
            precios_map[p.producto].append(
                {"numero": p.numero_precio, "precio": p.precio}
            )
        for e in PapProductoEtiqueta.objects.filter(producto__in=ids).order_by(
            "etiqueta"
        ):
            etiquetas_map[e.producto].append(e.etiqueta)
    return {
        "pap_precios_map": dict(precios_map),
        "pap_etiquetas_map": dict(etiquetas_map),
    }


class PapProductoSerializer(serializers.ModelSerializer):
    unidad_medida = UnidadDeMedidaDisplaySerializer()
    grupo = GrupoDisplaySerializer()
    subgrupo = SubgrupoDisplaySerializer()
    tipo_inventario = TipoDeInventarioDisplaySerializer(allow_null=True)
    tarifa_iva = DianTarifaIvaDisplaySerializer()
    tarifa_inc = DianTarifaIncDisplaySerializer()
    tarifa_ibua = DianIcuiTarifaDisplaySerializer()
    etiquetas = serializers.SerializerMethodField()
    precios = serializers.SerializerMethodField()

    class Meta:
        model = PapProducto
        fields = "__all__"

    def get_etiquetas(self, obj):
        """Obtener solo los nombres de las etiquetas (mapa batch en context)."""
        etiquetas_map = self.context.get("pap_etiquetas_map")
        if etiquetas_map is not None:
            return list(etiquetas_map.get(obj.id, []))

        return list(
            PapProductoEtiqueta.objects.filter(producto=obj.id)
            .values_list("etiqueta", flat=True)
            .order_by("etiqueta")
        )

    def get_precios(self, obj):
        """Obtener precios del producto (mapa batch en context)."""
        precios_map = self.context.get("pap_precios_map")
        if precios_map is not None:
            return precios_map.get(obj.id, [])

        precios = []
        for precio_obj in PapProductoPrecio.objects.filter(producto=obj.id):
            precios.append(
                {"numero": precio_obj.numero_precio, "precio": precio_obj.precio}
            )
        return precios


class KitComponenteComponenteSerializer(serializers.Serializer):
    """Serializer para componentes de kit en request"""

    producto_componente = serializers.IntegerField()
    cantidad = serializers.DecimalField(max_digits=10, decimal_places=2)


class KitComponenteCreateSerializer(serializers.Serializer):
    """Serializer para crear kits con componentes"""

    producto_kit = serializers.IntegerField()
    componentes = KitComponenteComponenteSerializer(many=True)


class KitComponenteUpdateSerializer(serializers.Serializer):
    """Serializer para actualizar componentes de kit"""

    producto_componente = serializers.IntegerField()
    cantidad = serializers.DecimalField(max_digits=10, decimal_places=2)


class KitComponenteSyncSerializer(serializers.Serializer):
    """Serializer para sincronizar componentes de kit (actualizar, crear y eliminar)"""

    componente_id = serializers.IntegerField(required=False, allow_null=True)
    producto_componente = serializers.IntegerField()
    cantidad = serializers.DecimalField(max_digits=10, decimal_places=2)


class KitComponenteSerializer(serializers.ModelSerializer):
    class Meta:
        model = KitComponente
        fields = "__all__"


class KitComponenteReadSerializer(serializers.ModelSerializer):
    producto_kit = ProductoDisplaySerializer()
    producto_componente = ProductoDisplaySerializer()

    class Meta:
        model = KitComponente
        fields = "__all__"


class CodigoBarrasSerializer(serializers.ModelSerializer):
    producto = ProductoDisplaySerializer()

    class Meta:
        model = ProductoCodigoBarra
        fields = "__all__"
