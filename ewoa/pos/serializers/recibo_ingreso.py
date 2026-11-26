from rest_framework import serializers

from ewoa.pos.models.recibos_ingreso_egreso import PosReciboIngreso


class PosReciboIngresoReadSerializer(serializers.ModelSerializer):
    bodega_desc = serializers.SerializerMethodField()
    tercero_desc = serializers.SerializerMethodField()
    vendedor_desc = serializers.SerializerMethodField()
    forma_de_pago_desc = serializers.SerializerMethodField()
    usuario = serializers.SerializerMethodField()

    class Meta:
        model = PosReciboIngreso
        fields = [
            "id",
            "bodega",
            "bodega_desc",
            "numero",
            "fecha",
            "tercero",
            "tercero_desc",
            "vendedor",
            "vendedor_desc",
            "forma_de_pago",
            "forma_de_pago_desc",
            "anulado",
            "valor",
            "observaciones",
            "usuario",
            "estado_interfaz_contabilidad",
            "created_at",
            "updated_at",
        ]

    def get_bodega_desc(self, obj: PosReciboIngreso) -> str:
        return obj.bodega.descripcion if obj.bodega_id else ""

    def get_tercero_desc(self, obj: PosReciboIngreso) -> str:
        if not obj.tercero_id:
            return ""
        t = obj.tercero
        if hasattr(t, "nombre_persona_o_empresa"):
            return str(t.nombre_persona_o_empresa).strip() or str(t)
        return str(t)

    def get_vendedor_desc(self, obj: PosReciboIngreso) -> str:
        if not obj.vendedor_id:
            return ""
        return obj.vendedor.nombre if obj.vendedor else ""

    def get_forma_de_pago_desc(self, obj: PosReciboIngreso) -> str:
        if not obj.forma_de_pago_id:
            return ""
        return obj.forma_de_pago.descripcion if obj.forma_de_pago else ""

    def get_usuario(self, obj: PosReciboIngreso) -> str:
        if not obj.usuario_id:
            return ""
        u = obj.usuario
        if u is None:
            return ""
        return u.get_username() if hasattr(u, "get_username") else str(u)
