"""
Entrada para listado de pedidos KDS por sección.
"""

from rest_framework import serializers


class KdsPedidosInputSerializer(serializers.Serializer):
    kds_seccion = serializers.IntegerField(required=True, min_value=1)
