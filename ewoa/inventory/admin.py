from django.contrib import admin

from .models import FormaDePago, FormaDePagoPlazo, MedioDePago, TipoDocumento

admin.ModelAdmin.list_per_page = 20
admin.ModelAdmin.list_select_related = True
admin.ModelAdmin.change_list_template = "admin/change_list_filter_sidebar.html"


class CodigoDescripcionAdmin(admin.ModelAdmin):
    list_display = ("codigo", "descripcion")
    search_fields = ("codigo", "descripcion")


@admin.register(TipoDocumento)
class DocumentTypeAdmin(admin.ModelAdmin):
    list_display = (
        "codigo",
        "descripcion",
        "naturaleza",
        "activo",
    )
    list_filter = ("activo", "naturaleza")
    search_fields = ("codigo", "descripcion")


class FormaDePagoPlazoInline(admin.TabularInline):
    model = FormaDePagoPlazo
    extra = 1
    fields = ("plazo", "porcentaje_valor", "porcentaje_iva")


@admin.register(FormaDePago)
class PaymentMethodAdmin(admin.ModelAdmin):
    list_display = (
        "descripcion",
        "solicitar_numero_autorizacion",
        "medio_pago_dian",
        "metodo_pago_dian",
        "codigo_externo",
        "created_at",
    )
    list_filter = ("solicitar_numero_autorizacion", "metodo_pago_dian")
    search_fields = (
        "descripcion",
        "codigo_externo",
    )
    inlines = [FormaDePagoPlazoInline]


@admin.register(FormaDePagoPlazo)
class FormaDePagoPlazoAdmin(admin.ModelAdmin):
    list_display = (
        "forma_de_pago",
        "plazo",
        "porcentaje_valor",
        "porcentaje_iva",
        "created_at",
    )
    list_filter = ("forma_de_pago", "plazo")
    search_fields = ("forma_de_pago__descripcion",)
    raw_id_fields = ["forma_de_pago"]


@admin.register(MedioDePago)
class MedioDePagoAdmin(admin.ModelAdmin):
    list_display = (
        "codigo",
        "descripcion",
        "contado",
        "activo",
    )
    list_filter = ("activo", "contado")
    search_fields = ("codigo", "descripcion", "contado", "activo")
