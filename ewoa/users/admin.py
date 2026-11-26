from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from ewoa.users.models import (
    AppLabelEspanol,
    LogAcceso,
    ModeloEspanol,
    PermissionEspanol,
)

User = get_user_model()


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """
    Admin personalizado para el modelo User que filtra por empresa.
    """

    ordering = ["username"]
    list_display = ["username", "name", "email", "empresa", "is_staff", "is_active"]
    list_filter = ["empresa", "is_staff", "is_active"]
    search_fields = ["username", "name", "email", "codigo_vendedor"]

    fieldsets = (
        (None, {"fields": ("username", "password")}),
        (_("Personal info"), {"fields": ("name", "email")}),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        (_("Important dates"), {"fields": ("last_login", "date_joined")}),
        (_("Empresa"), {"fields": ("empresa", "bodega")}),
        (_("Configuración"), {"fields": ("logo",)}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "email", "password1", "password2"),
            },
        ),
        (_("Empresa"), {"fields": ("empresa", "bodega")}),
    )

    def get_form(self, request, obj=None, **kwargs):
        """
        Personaliza el formulario para mostrar que se puede usar email o username.
        """
        form = super().get_form(request, obj, **kwargs)
        if "username" in form.base_fields:
            form.base_fields["username"].label = "Username (o Email para login)"
            form.base_fields["username"].help_text = (
                "Para el login puedes usar tu email o username"
            )
        return form

    def get_queryset(self, request):
        """
        Usa el manager personalizado que filtra por empresa.
        """
        return User.objects.all()

    def save_model(self, request, obj, form, change):
        """
        Asigna automáticamente la empresa del usuario actual si no se especifica.
        """
        if not change and not obj.empresa:
            # Si es un usuario nuevo y no tiene empresa asignada
            current_user = request.user
            if hasattr(current_user, "empresa") and current_user.empresa:
                obj.empresa = current_user.empresa

        super().save_model(request, obj, form, change)


@admin.register(LogAcceso)
class LogAccesoAdmin(admin.ModelAdmin):
    """Admin para el modelo LogAcceso"""

    list_display = [
        "usuario",
        "tipo_acceso",
        "metodo",
        "inicio_sesion",
        "cierre_sesion",
        "ip_publica",
        "exitoso",
    ]
    list_filter = ["tipo_acceso", "metodo", "exitoso", "inicio_sesion"]
    search_fields = ["usuario__username", "usuario__email", "ip_publica"]
    readonly_fields = ["inicio_sesion", "duracion_sesion_segundos"]
    date_hierarchy = "inicio_sesion"

    fieldsets = (
        ("Información del Usuario", {"fields": ("usuario", "tipo_acceso", "metodo")}),
        (
            "Detalles de Acceso",
            {"fields": ("inicio_sesion", "cierre_sesion", "duracion_sesion_segundos")},
        ),
        (
            "Información Técnica",
            {"fields": ("user_agent", "ip_publica", "exitoso", "detalles_error")},
        ),
    )

    def duracion_sesion_segundos(self, obj):
        """Muestra la duración de la sesión en segundos"""
        duracion = obj.duracion_sesion
        if duracion:
            return f"{int(duracion.total_seconds())} segundos"
        return "Sesión activa"

    duracion_sesion_segundos.short_description = "Duración de Sesión"

    def has_add_permission(self, request):
        """No permitir crear logs manualmente"""
        return False

    def has_change_permission(self, request, obj=None):
        """No permitir editar logs"""
        return False


#
# Registrar el modelo proxy de permisos en español
@admin.register(PermissionEspanol)
class PermissionEspanolAdmin(admin.ModelAdmin):
    """Admin para permisos en español"""

    list_display = ["permission", "nombre_espanol", "fecha_traduccion"]
    list_filter = ["fecha_traduccion"]
    search_fields = ["permission__name", "nombre_espanol"]
    readonly_fields = ["fecha_traduccion"]

    def permission_name(self, obj):
        """Muestra el nombre del permiso"""
        return obj.permission.name

    permission_name.short_description = "Nombre del Permiso"

    def permission_codename(self, obj):
        """Muestra el codename del permiso"""
        return obj.permission.codename

    permission_codename.short_description = "Codename"

    def permission_content_type(self, obj):
        """Muestra el content type del permiso"""
        return f"{obj.permission.content_type.app_label}.{obj.permission.content_type.model}"

    permission_content_type.short_description = "Content Type"


@admin.register(AppLabelEspanol)
class AppLabelEspanolAdmin(admin.ModelAdmin):
    """Admin para traducciones de app labels"""

    list_display = ["app_label", "nombre_espanol", "fecha_traduccion"]
    list_filter = ["fecha_traduccion"]
    search_fields = ["app_label", "nombre_espanol"]
    readonly_fields = ["fecha_traduccion"]
    ordering = ["app_label"]


@admin.register(ModeloEspanol)
class ModeloEspanolAdmin(admin.ModelAdmin):
    """Admin para traducciones de modelos"""

    list_display = ["app_label", "modelo", "nombre_espanol", "fecha_traduccion"]
    list_filter = ["fecha_traduccion", "app_label"]
    search_fields = ["app_label", "modelo", "nombre_espanol"]
    readonly_fields = ["fecha_traduccion"]
    ordering = ["app_label", "modelo"]
