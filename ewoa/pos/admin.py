from django.contrib import admin

from ewoa.pos.models.kds import PosKdsGrupoSeccion, PosKdsSeccion


class PosKdsGrupoSeccionInline(admin.TabularInline):
    """Inline para grupos asociados a sección KDS."""

    model = PosKdsGrupoSeccion
    extra = 0


@admin.register(PosKdsSeccion)
class PosKdsSeccionAdmin(admin.ModelAdmin):
    """Admin para secciones KDS."""

    list_display = ("descripcion", "activo", "created_at", "updated_at")
    search_fields = ("descripcion",)
    list_filter = ("activo",)
    inlines = (PosKdsGrupoSeccionInline,)
