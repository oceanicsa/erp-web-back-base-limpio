from django.contrib import admin

from ewoa.pos_qr.models import QrTableToken, QrTableTokenIndex


@admin.register(QrTableToken)
class QrTableTokenAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "mesa",
        "token",
        "is_active",
        "created_at",
        "regenerated_at",
    )
    list_filter = ("is_active",)
    search_fields = ("token", "mesa__descripcion")
    readonly_fields = ("created_at", "regenerated_at")


@admin.register(QrTableTokenIndex)
class QrTableTokenIndexAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "empresa",
        "mesa_id",
        "token",
        "is_active",
        "created_at",
        "regenerated_at",
    )
    list_filter = ("is_active",)
    search_fields = ("token", "empresa__nombre")
    readonly_fields = ("created_at", "regenerated_at")

    def get_queryset(self, request):
        return super().get_queryset(request).using("default")
