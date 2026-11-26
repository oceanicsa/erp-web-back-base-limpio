from rest_framework import serializers


class BaseDisplaySerializer(serializers.ModelSerializer):
    value = serializers.SerializerMethodField()
    display_name = serializers.SerializerMethodField()

    class Meta:
        abstract = True
        fields = ["value", "display_name"]

    def get_value(self, obj):
        return obj.id

    def get_display_name(self, obj):
        return f"{obj.codigo} - {obj.descripcion}"
