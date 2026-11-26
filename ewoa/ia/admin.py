from django.contrib import admin

from ewoa.ia.models import (
    IaConfiguracionEmpresa,
    IaConsultaAuditoria,
    IaConversacion,
    IaMensaje,
)


@admin.register(IaConfiguracionEmpresa)
class IaConfiguracionEmpresaAdmin(admin.ModelAdmin):
    list_display = ("id", "habilitado_empresa", "updated_at")


@admin.register(IaConversacion)
class IaConversacionAdmin(admin.ModelAdmin):
    list_display = ("id", "usuario", "modulo_activo", "titulo", "created_at")
    list_filter = ("modulo_activo",)


@admin.register(IaMensaje)
class IaMensajeAdmin(admin.ModelAdmin):
    list_display = ("id", "conversacion", "rol", "created_at")
    list_filter = ("rol",)


@admin.register(IaConsultaAuditoria)
class IaConsultaAuditoriaAdmin(admin.ModelAdmin):
    list_display = ("id", "usuario", "canal", "action_type", "created_at")
    list_filter = ("canal", "action_type")
