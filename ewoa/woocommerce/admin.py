from django.contrib import admin

from ewoa.woocommerce.models.connection import EcommerceConnection
from ewoa.woocommerce.models.sync_log import WooCommerceSyncLog


@admin.register(EcommerceConnection)
class EcommerceConnectionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "platform",
        "status",
        "store_url",
        "last_sync_at",
        "updated_at",
    )
    list_filter = ("platform", "status")
    readonly_fields = (
        "credentials_encrypted",
        "webhook_secret_encrypted",
        "created_at",
        "updated_at",
    )


@admin.register(WooCommerceSyncLog)
class WooCommerceSyncLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "operacion",
        "estado",
        "duracion_ms",
        "usuario_username",
        "created_at",
    )
    list_filter = ("operacion", "estado")
    search_fields = ("usuario_username", "error_mensaje")
    readonly_fields = ("created_at", "updated_at", "parametros", "respuesta")
