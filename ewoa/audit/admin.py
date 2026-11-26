from django.contrib import admin

from .models import LogEntry


@admin.register(LogEntry)
class LogEntryAdmin(admin.ModelAdmin):
    list_display = (
        "action",
        "content_type",
        "human_identification",
        "changes",
        "actor",
        "timestamp",
    )
    list_filter = ("action", "actor", "content_type")
    search_fields = ("human_identification", "changes")
    list_select_related = ("actor", "content_type")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
