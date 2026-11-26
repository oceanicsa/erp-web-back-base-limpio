from django.contrib import admin

from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContable,
)
from ewoa.contabilidad.models.uvt import Uvt


@admin.register(PlanDeCuentas)
class PlanDeCuentasAdmin(admin.ModelAdmin):
    list_display = (
        "cuenta_contable",
        "descripcion",
        "tipo_cuenta",
        "naturaleza",
        "activo",
    )
    list_filter = ("tipo_cuenta", "naturaleza", "activo")
    search_fields = ("cuenta_contable", "descripcion")
    raw_id_fields = ("cuenta_padre",)


@admin.register(TipoComprobante)
class TipoComprobanteAdmin(admin.ModelAdmin):
    list_display = ("codigo", "descripcion", "activo", "created_at")
    list_filter = ("activo",)
    search_fields = ("codigo", "descripcion")


@admin.register(TipoComprobanteConsecutivo)
class TipoComprobanteConsecutivoAdmin(admin.ModelAdmin):
    list_display = (
        "tipo_comprobante",
        "bodega",
        "consecutivo",
        "created_at",
        "updated_at",
    )
    list_filter = ("tipo_comprobante", "bodega")
    search_fields = (
        "tipo_comprobante__codigo",
        "tipo_comprobante__descripcion",
        "bodega__descripcion",
        "bodega__prefijo",
    )
    raw_id_fields = ("tipo_comprobante", "bodega")


@admin.register(DocumentoCt)
class DocumentoCtAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "tipo_comprobante",
        "prefijo",
        "numero_documento",
        "fecha_texto",
        "estado_edicion",
        "anulado",
        "total_debitos",
        "total_creditos",
    )
    list_filter = ("estado_edicion", "anulado", "anio", "mes")
    search_fields = (
        "prefijo",
        "numero_documento",
        "documento_externo",
        "tipo_comprobante__codigo",
    )
    raw_id_fields = (
        "tipo_comprobante",
        "tercero",
        "documento_inv_origen",
        "recibo_origen",
        "comp_egreso_origen",
        "usuario",
    )


@admin.register(DocumentoCtItem)
class DocumentoCtItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "documento",
        "numero_item",
        "cuenta_contable",
        "debito_credito",
        "valor_movimiento",
        "tercero",
        "centro_costo",
    )
    list_filter = ("debito_credito",)
    search_fields = (
        "documento__prefijo",
        "documento__numero_documento",
        "cuenta_contable__cuenta_contable",
        "cuenta_contable__descripcion",
    )
    raw_id_fields = ("documento", "cuenta_contable", "tercero", "centro_costo")


@admin.register(SaldoContable)
class SaldoContableAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "anio",
        "mes",
        "cuenta_contable",
        "tercero",
        "centro_costo",
        "saldo_anterior",
        "total_debitos",
        "total_creditos",
    )
    list_filter = ("anio", "mes")
    search_fields = (
        "cuenta_contable__cuenta_contable",
        "cuenta_contable__descripcion",
        "tercero__identificacion",
        "tercero__descripcion",
    )
    raw_id_fields = ("cuenta_contable", "tercero", "centro_costo")


@admin.register(Uvt)
class UvtAdmin(admin.ModelAdmin):
    list_display = ("id", "anio", "valor", "created_at", "updated_at")
    ordering = ("-anio",)


@admin.register(ConceptoRetencion)
class ConceptoRetencionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "concepto",
        "anio",
        "valor_base_uvt",
        "pct_declarante",
        "pct_no_declarante",
        "updated_at",
    )
    ordering = ("-anio", "concepto")
    list_filter = ("anio",)
    search_fields = ("concepto",)


@admin.register(TipoInventarioRetencionCuentaContable)
class TipoInventarioRetencionCuentaContableAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "grupo",
        "clase_documento",
        "cuenta_retefuente_declarante",
        "cuenta_retefuente_no_declarante",
        "cuenta_reteica_declarante",
        "cuenta_reteica_no_declarante",
        "updated_at",
    )
    list_filter = ("clase_documento",)
    search_fields = ("grupo__descripcion",)
    raw_id_fields = (
        "grupo",
        "cuenta_retefuente_declarante",
        "cuenta_retefuente_no_declarante",
        "cuenta_reteica_declarante",
        "cuenta_reteica_no_declarante",
    )
