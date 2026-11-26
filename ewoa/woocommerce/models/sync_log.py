"""Registro de sincronizaciones WooCommerce (auditoría, similar a FaclatamPeticion)."""

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class WooCommerceSyncOperacion(models.TextChoices):
    WEBHOOKS = "webhooks", _("Webhooks")
    PRODUCTOS = "productos", _("Productos")
    IMAGENES = "imagenes", _("Imágenes")
    PEDIDO_WEBHOOK = "pedido_webhook", _("Pedido (webhook entrante)")


class WooCommerceSyncEstado(models.TextChoices):
    PENDIENTE = "pendiente", _("Pendiente")
    PROCESANDO = "procesando", _("Procesando")
    COMPLETADO = "completado", _("Completado")
    ERROR = "error", _("Error")


class WooCommerceSyncLog(CreateUpdateMixin):
    operacion = models.CharField(
        max_length=32,
        choices=WooCommerceSyncOperacion.choices,
        verbose_name=_("operación"),
    )
    estado = models.CharField(
        max_length=16,
        choices=WooCommerceSyncEstado.choices,
        default=WooCommerceSyncEstado.PENDIENTE,
        verbose_name=_("estado"),
    )
    parametros = models.JSONField(
        default=dict, blank=True, verbose_name=_("parámetros")
    )
    respuesta = models.JSONField(default=dict, blank=True, verbose_name=_("respuesta"))
    error_mensaje = models.TextField(null=True, blank=True, verbose_name=_("error"))
    duracion_ms = models.PositiveIntegerField(
        null=True, blank=True, verbose_name=_("duración (ms)")
    )
    usuario_username = models.CharField(
        max_length=150,
        null=True,
        blank=True,
        verbose_name=_("usuario"),
    )

    class Meta:
        app_label = "woocommerce"
        db_table = "woo_sync_log"
        verbose_name = _("log sincronización WooCommerce")
        verbose_name_plural = _("logs sincronización WooCommerce")
        ordering = ["-created_at"]
        # Nombres fijados igual que migración 0001_initial para evitar “drift” en migrate / makemigrations
        indexes = [
            models.Index(
                fields=["operacion", "estado"], name="woo_sync_lo_operaci_idx"
            ),
            models.Index(fields=["-created_at"], name="woo_sync_lo_created_idx"),
        ]

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []

    def __str__(self) -> str:
        return f"WooSyncLog({self.operacion}, {self.estado}, id={self.pk})"
