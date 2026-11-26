from rest_framework import serializers

from ewoa.pos.models.kds import PosKdsGrupoSeccion, PosKdsSeccion


class GrupoSeccionItemSerializer(serializers.Serializer):
    """Serializer para item de grupo en la respuesta de sección."""

    grupo = serializers.IntegerField(source="grupo_id")
    grupo_desc = serializers.CharField(source="grupo.descripcion", read_only=True)


class KdsSeccionReadSerializer(serializers.ModelSerializer):
    """Serializer de lectura para PosKdsSeccion con grupos asociados."""

    grupos_ = serializers.SerializerMethodField()
    bodega_desc = serializers.CharField(
        source="bodega.descripcion",
        read_only=True,
    )

    class Meta:
        model = PosKdsSeccion
        fields = [
            "id",
            "descripcion",
            "activo",
            "created_at",
            "updated_at",
            "grupos_",
            "bodega",
            "bodega_desc",
            "impresora_id",
            "nombre_impresora",
        ]

    def get_grupos_(self, obj: PosKdsSeccion) -> list:
        """Obtener lista de grupos asociados con formato {grupo: int, grupo_desc: str}."""
        # Si el service ya hizo prefetch_related('grupos_seccion__grupo'),
        # Django guarda el resultado en el cache del objeto y evitamos N+1.
        prefetched_cache = getattr(obj, "_prefetched_objects_cache", {})
        if "grupos_seccion" in prefetched_cache:
            asociaciones = obj.grupos_seccion.all()
        else:
            # Fallback seguro: si no hay prefetch, hacemos una consulta con select_related.
            asociaciones = PosKdsGrupoSeccion.objects.filter(
                seccion=obj
            ).select_related("grupo")
        return [
            {"grupo": a.grupo_id, "grupo_desc": a.grupo.descripcion}
            for a in asociaciones
        ]


class KdsSeccionWriteSerializer(serializers.Serializer):
    """Serializer de escritura para crear/actualizar PosKdsSeccion."""

    descripcion = serializers.CharField(required=True, allow_blank=False)
    bodega = serializers.IntegerField(required=True, allow_null=False)
    activo = serializers.BooleanField(required=False, default=True)
    grupos_adicionados = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
    )
    grupos_removidos = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
    )
    impresora_id = serializers.IntegerField(
        required=False,
        allow_null=True,
    )
    nombre_impresora = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=255,
    )
