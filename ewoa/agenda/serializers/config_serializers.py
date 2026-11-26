from rest_framework import serializers


class AgendaConfigUpdateSerializer(
    serializers.Serializer
):  # pylint: disable=abstract-method
    facturar_desde_agenda = serializers.BooleanField(required=False)
    tipo_documento_id = serializers.IntegerField(required=False, allow_null=True)
    pedir_profesional = serializers.BooleanField(required=False)
    cupos_simultaneos = serializers.IntegerField(required=False, min_value=1)
    antelacion_reserva_horas = serializers.IntegerField(required=False, min_value=0)
    antelacion_cancelar_horas = serializers.IntegerField(required=False, min_value=0)
    antelacion_reprogramar_horas = serializers.IntegerField(required=False, min_value=0)
    nombre_negocio_link = serializers.CharField(
        required=False, allow_blank=True, max_length=200
    )
    vendedores_por_sede = serializers.ListField(
        child=serializers.DictField(),
        required=False,
    )
    vendedores_por_bodega = serializers.ListField(
        child=serializers.DictField(),
        required=False,
    )
