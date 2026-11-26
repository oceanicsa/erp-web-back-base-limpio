from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.models.tipo_inventario import TipoDeInventario

from .models import (
    Concepto,
    CondicionPago,
    ConfiguracionGeneral,
    Disenio,
    PropiedadGenerica,
    PropiedadGenericaGrupoOpciones,
    PropiedadGenericaOpcion,
    Suscriptor,
    SuscriptorContacto,
    SuscriptorEmpresa,
    SuscriptorRestriccion,
    UnidadDeMedida,
    UnidadDeNegocio,
)

admin.ModelAdmin.list_per_page = 20
admin.ModelAdmin.list_select_related = True
admin.ModelAdmin.change_list_template = "admin/change_list_filter_sidebar.html"


class CodigoDescripcionAdmin(admin.ModelAdmin):
    list_display = ("codigo", "descripcion")
    search_fields = ("codigo", "descripcion")


class CodigoDescripcionItemsAdmin(admin.ModelAdmin):
    list_display = ("codigo", "descripcion")
    search_fields = ("codigo", "descripcion")


@admin.register(Concepto)
class ConceptoAdmin(CodigoDescripcionItemsAdmin):
    pass


@admin.register(ActividadEconomica)
class ActividadEconomicaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "descripcion")
    search_fields = ("codigo", "descripcion")


@admin.register(CentroDeCosto)
class CentroDeCostoAdmin(admin.ModelAdmin):
    list_display = ("descripcion", "activo")
    search_fields = ("descripcion",)
    list_filter = ("activo",)


@admin.register(CondicionPago)
class CondicionPagoAdmin(admin.ModelAdmin):
    list_display = ("codigo", "descripcion", "dias")
    search_fields = ("codigo", "descripcion")
    list_filter = ("dias",)


@admin.register(ConfiguracionGeneral)
class ConfiguracionGeneralAdmin(admin.ModelAdmin):
    list_display = ("configuracion", "valor_texto", "valor_numero")
    search_fields = ("configuracion", "valor_texto")
    list_filter = ("configuracion",)


@admin.register(Disenio)
class DisenioAdmin(CodigoDescripcionItemsAdmin):
    pass


@admin.register(UnidadDeMedida)
class UnidadDeMedidaAdmin(CodigoDescripcionItemsAdmin):
    pass


@admin.register(TipoDeInventario)
class TipoDeInventarioAdmin(admin.ModelAdmin):
    list_display = ("descripcion",)
    search_fields = ("descripcion",)


@admin.register(PropiedadGenerica)
class GenericPropertyPropiedadGenericaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "descripcion", "requerido")
    search_fields = (
        "codigo",
        "descripcion",
        "requerido",
    )


class PropiedadGenericaOpcionInlineAdmin(admin.TabularInline):
    model = PropiedadGenericaOpcion
    extra = 1


@admin.register(PropiedadGenericaGrupoOpciones)
class PropiedadGenericaGrupoOpcionesAdmin(admin.ModelAdmin):
    inlines = (PropiedadGenericaOpcionInlineAdmin,)
    search_fields = ("codigo",)


@admin.register(Grupo)
class GrupoAdmin(admin.ModelAdmin):
    list_display = ("descripcion", "created_at", "updated_at")
    search_fields = ("descripcion",)


@admin.register(Subgrupo)
class SubgrupoAdmin(admin.ModelAdmin):
    list_display = ("grupo", "descripcion")
    search_fields = ("descripcion",)
    list_filter = ("grupo",)


@admin.register(Pais)
class PaisAdmin(admin.ModelAdmin):
    list_display = ("codigo_dane", "codigo_iso", "faclatam_id", "descripcion")
    search_fields = ("codigo_dane", "codigo_iso", "faclatam_id")
    list_filter = ("codigo_dane", "codigo_iso", "faclatam_id")


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ("descripcion", "pais", "faclatam_id")
    search_fields = (
        "descripcion",
        "pais__descripcion",
    )
    list_filter = ("pais",)


@admin.register(Ciudad)
class CiudadAdmin(admin.ModelAdmin):
    list_display = ("descripcion", "region", "codigo_dane", "faclatam_id")
    search_fields = ("descripcion", "region", "codigo_dane", "faclatam_id")
    list_filter = ("region",)


@admin.register(TipoDeIdentificacion)
class TipoDeIdentificacionTypeAdmin(admin.ModelAdmin):
    list_display = (
        "codigo_dian",
        "descripcion",
        "requiere_nombre_completo",
        "reportar_direccion",
    )
    search_fields = ("codigo_dian", "descripcion")
    list_filter = ("requiere_nombre_completo", "reportar_direccion")


@admin.register(UnidadDeNegocio)
class UnidadDeNegocioAdmin(CodigoDescripcionAdmin):
    pass


@admin.register(Tercero)
class TerceroAdmin(admin.ModelAdmin):
    list_display = (
        "tipo_identificacion",
        "identificacion",
        "nombre_1",
        "apellido_1",
        "es_cliente",
        "es_proveedor",
        "activo",
    )

    search_fields = (
        "identificacion",
        "nombre_1",
        "nombre_2",
        "apellido_1",
        "apellido_2",
    )
    list_filter = (
        "tipo_identificacion",
        "es_cliente",
        "es_proveedor",
        "activo",
    )

    def tipo_identificacion(self, obj):
        return obj.tipo_identificacion.codigo

    tipo_identificacion.admin_order_field = "tipo_identificacion__codigo"  # type: ignore[attr-defined] # Allows column order sorting
    tipo_identificacion.short_description = "tipo identificación"  # type: ignore[attr-defined] # Renames column head


@admin.register(DianTarifaIva)
class DianTarifaIvaAdmin(admin.ModelAdmin):
    list_display = (
        "porcentaje",
        "descripcion",
        "exento",
        "excluido",
    )
    search_fields = ("descripcion",)
    list_filter = ("exento", "excluido")


# Nuevos modelos agregados al admin
@admin.register(Suscriptor)
class SuscriptorAdmin(admin.ModelAdmin):
    list_display = ("nombre", "identificacion", "email", "subdominio", "estado")
    search_fields = ("nombre", "identificacion", "email", "subdominio")
    list_filter = ("estado", "demo_activo")


@admin.register(SuscriptorEmpresa)
class SuscriptorEmpresaAdmin(admin.ModelAdmin):
    list_display = ("suscriptor", "nit", "razon_social", "email", "activo")
    search_fields = ("suscriptor__nombre", "nit", "razon_social")
    list_filter = ("activo", "es_empresa_principal")


@admin.register(SuscriptorContacto)
class SuscriptorContactoAdmin(admin.ModelAdmin):
    list_display = ("suscriptor", "nombre", "email", "telefono")
    search_fields = ("suscriptor__nombre", "nombre", "email")


@admin.register(SuscriptorRestriccion)
class SuscriptorRestriccionAdmin(admin.ModelAdmin):
    list_display = (
        "suscriptor",
        "empresas_contratadas",
        "usuarios_contratados",
        "activo",
    )
    search_fields = ("suscriptor__nombre",)
    list_filter = ("activo",)
