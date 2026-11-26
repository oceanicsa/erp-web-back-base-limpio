from rest_framework import serializers

from ewoa.common.models.periodo import Periodo


class PeriodoSerializer(serializers.ModelSerializer):
    estado_desc = serializers.SerializerMethodField()

    class Meta:
        model = Periodo
        fields = "__all__"

    def get_estado_desc(self, obj: Periodo) -> str:
        return obj.get_estado_display().lower()
