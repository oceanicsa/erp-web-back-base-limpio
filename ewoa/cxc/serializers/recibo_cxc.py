"""
Serializers de recibo CxC.
"""

from decimal import Decimal

from rest_framework import serializers

from ewoa.cxc.models import ReciboCaja, ReciboCuentaBancaria, ReciboFacturaPagada
from ewoa.cxc.utils.estado_historial_recibo import (
    calcular_estado_historial_recibo,
    metricas_estado_historial_de_recibo,
)
from ewoa.cxc.utils.interfaz_contabilidad import (
    recibo_cxc_incluye_saldo_inicial,
    recibo_cxc_tiene_detalle_contabilizable,
    recibo_cxc_sincronizar_estado_interfaz_si_desfasado,
)


class ReciboCuentaBancariaDetalleSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReciboCuentaBancaria
        fields = ("forma_pago", "cuenta_bancaria_caja", "valor_recibido")


class ReciboFacturaPagadaDetalleSerializer(serializers.ModelSerializer):
    """Detalle con `documento` = id en `inm_documento`."""

    factura = serializers.IntegerField(source="documento_id", read_only=True)
    factura_cxc_id = serializers.SerializerMethodField()
    factura_prefijo = serializers.CharField(source="documento.prefijo", read_only=True)
    factura_numero = serializers.IntegerField(
        source="documento.numero_documento",
        read_only=True,
    )
    factura_valor_total = serializers.SerializerMethodField()
    factura_saldo_actual = serializers.SerializerMethodField()
    documento_prefijo = serializers.CharField(
        source="documento.prefijo", read_only=True
    )
    documento_numero = serializers.IntegerField(
        source="documento.numero_documento",
        read_only=True,
    )
    documento_fecha = serializers.DateField(source="documento.fecha", read_only=True)
    documento_fecha_vencimiento = serializers.DateField(
        source="documento.cxc_documento.fecha_vencimiento", read_only=True
    )

    def _documento_cxc(self, obj):
        return getattr(obj.documento, "cxc_documento", None)

    def get_factura_cxc_id(self, obj):
        doc_cxc = self._documento_cxc(obj)
        return doc_cxc.id if doc_cxc else None

    def get_factura_valor_total(self, obj):
        doc_cxc = self._documento_cxc(obj)
        if not doc_cxc:
            return None
        return doc_cxc.valor_factura or doc_cxc.valor_notas_debito

    def get_factura_saldo_actual(self, obj):
        doc_cxc = self._documento_cxc(obj)
        return doc_cxc.saldo if doc_cxc else None

    class Meta:
        model = ReciboFacturaPagada
        fields = (
            "factura",
            "factura_cxc_id",
            "factura_prefijo",
            "factura_numero",
            "factura_valor_total",
            "factura_saldo_actual",
            "documento",
            "documento_prefijo",
            "documento_numero",
            "documento_fecha",
            "documento_fecha_vencimiento",
            "valor_pagado",
            "valor_descuento",
            "valor_retefuente",
            "valor_reteica",
            "ajuste_al_peso",
        )


class ReciboCajaReadSerializer(serializers.ModelSerializer):
    bodega_desc = serializers.CharField(source="bodega.descripcion", read_only=True)
    bodega_prefijo = serializers.CharField(source="bodega.prefijo", read_only=True)
    tercero_desc = serializers.SerializerMethodField()
    valor_recibido = serializers.SerializerMethodField()
    estado_historial = serializers.SerializerMethodField()
    incluye_saldo_inicial_cxc = serializers.SerializerMethodField()
    contabilizacion_motor_disponible = serializers.SerializerMethodField()

    def get_incluye_saldo_inicial_cxc(self, obj) -> bool:
        return recibo_cxc_incluye_saldo_inicial(obj)

    def get_contabilizacion_motor_disponible(self, obj) -> bool:
        return recibo_cxc_tiene_detalle_contabilizable(obj)

    def get_tercero_desc(self, obj):
        t = obj.tercero
        if not t:
            return ""
        partes = [t.nombre_1, t.nombre_2, t.apellido_1, t.apellido_2]
        nombre = " ".join(p for p in partes if p).strip()
        return nombre or t.descripcion or ""

    valor_cuenta_bancaria = ReciboCuentaBancariaDetalleSerializer(
        source="cuentas_bancarias",
        many=True,
        read_only=True,
    )
    facturas_pagadas = ReciboFacturaPagadaDetalleSerializer(many=True, read_only=True)
    numero_recibo = serializers.IntegerField(read_only=True)
    usuario = serializers.CharField(source="usuario.username", read_only=True)

    class Meta:
        model = ReciboCaja
        fields = (
            "id",
            "bodega",
            "bodega_desc",
            "bodega_prefijo",
            "tipo_documento_recibo",
            "numero_recibo",
            "fecha",
            "tercero",
            "tercero_desc",
            "descripcion",
            "anulado",
            "estado_interfaz_contabilidad",
            "incluye_saldo_inicial_cxc",
            "contabilizacion_motor_disponible",
            "valor_recibido",
            "estado_historial",
            "valor_excedente",
            "valor_anticipo_aplicado",
            "ajuste_al_peso",
            "saldo_cartera",
            "usuario",
            "created_at",
            "updated_at",
            "valor_cuenta_bancaria",
            "facturas_pagadas",
        )

    def get_valor_recibido(self, obj):
        total = getattr(obj, "valor_recibido", None)
        if total is not None:
            return total
        if getattr(obj, "_total_caja", None) is not None:
            return obj._total_caja
        return sum(
            (x.valor_recibido for x in obj.cuentas_bancarias.all()), Decimal("0")
        )

    def get_estado_historial(self, obj) -> str:
        total_caja, cnt = metricas_estado_historial_de_recibo(obj)
        anticipo = obj.valor_anticipo_aplicado or Decimal("0")
        return calcular_estado_historial_recibo(
            anulado=bool(obj.anulado),
            total_caja=total_caja,
            valor_anticipo_aplicado=anticipo,
            cantidad_facturas=cnt,
        )

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        rep["estado_interfaz_contabilidad"] = (
            recibo_cxc_sincronizar_estado_interfaz_si_desfasado(instance)
        )
        return rep
