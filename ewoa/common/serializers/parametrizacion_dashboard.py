from rest_framework import serializers


class ParametrizacionDashboardVisibilidadSerializer(serializers.Serializer):
    codigo = serializers.CharField(max_length=64)
    visualizar = serializers.BooleanField()
