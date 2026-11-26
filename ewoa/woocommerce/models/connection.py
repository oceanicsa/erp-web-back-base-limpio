"""Conexión e-commerce del tenant (una por empresa)."""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.woocommerce.utils.credentials_crypto import (
    decrypt_credentials,
    encrypt_credentials,
)


class EcommercePlatform(models.TextChoices):
    WOOCOMMERCE = "woocommerce", _("WooCommerce")
    SHOPIFY = "shopify", _("Shopify")


class EcommerceConnectionStatus(models.TextChoices):
    DISCONNECTED = "disconnected", _("Desconectado")
    ACTIVE = "active", _("Activo")
    PAUSED = "paused", _("Pausado")
    ERROR = "error", _("Error")


class EcommerceLastSyncStatus(models.TextChoices):
    SUCCESS = "success", _("Exitoso")
    ERROR = "error", _("Error")
    RUNNING = "running", _("En ejecución")


class EcommerceConnection(CreateUpdateMixin):
    """
    Configuración autogestionable de la tienda conectada.

    Una sola fila por base de datos empresa; credenciales en ``credentials_encrypted``.
    """

    platform = models.CharField(
        max_length=32,
        choices=EcommercePlatform.choices,
        default=EcommercePlatform.WOOCOMMERCE,
        verbose_name=_("plataforma"),
    )
    status = models.CharField(
        max_length=16,
        choices=EcommerceConnectionStatus.choices,
        default=EcommerceConnectionStatus.DISCONNECTED,
        verbose_name=_("estado"),
    )
    store_url = models.CharField(
        max_length=500,
        blank=True,
        default="",
        verbose_name=_("URL de la tienda"),
    )
    credentials_encrypted = models.TextField(
        blank=True,
        default="",
        verbose_name=_("credenciales cifradas"),
    )
    webhook_secret_encrypted = models.TextField(
        blank=True,
        default="",
        verbose_name=_("secreto webhook cifrado"),
    )

    sync_productos = models.BooleanField(
        default=True, verbose_name=_("sincronizar productos")
    )
    sync_terceros = models.BooleanField(
        default=False, verbose_name=_("sincronizar terceros")
    )
    sync_transacciones = models.BooleanField(
        default=True, verbose_name=_("sincronizar transacciones")
    )

    sync_schedule_enabled = models.BooleanField(
        default=False,
        verbose_name=_("job programado habilitado"),
    )
    sync_schedule_time = models.TimeField(
        null=True,
        blank=True,
        verbose_name=_("hora del job diario"),
    )

    batch_limit = models.PositiveSmallIntegerField(
        default=100, verbose_name=_("tamaño de lote")
    )
    precio_numero = models.PositiveSmallIntegerField(
        default=1,
        verbose_name=_("número de precio ERP"),
    )
    registrar_categorias_grupos = models.BooleanField(
        default=False,
        verbose_name=_("grupos como categorías Woo"),
    )
    bodegas_stock_ids = models.CharField(
        max_length=500,
        blank=True,
        default="",
        verbose_name=_("IDs bodegas para stock (coma)"),
    )
    pedido_tipo_documento_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=None,
        verbose_name=_("ID tipo de documento para pedidos Woo"),
    )
    pedido_bodega_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        default=None,
        verbose_name=_("ID bodega para pedidos Woo"),
    )

    last_sync_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("última sincronización")
    )
    last_sync_status = models.CharField(
        max_length=16,
        choices=EcommerceLastSyncStatus.choices,
        blank=True,
        default="",
        verbose_name=_("estado última sync"),
    )
    last_sync_summary = models.JSONField(
        default=dict, blank=True, verbose_name=_("resumen última sync")
    )

    last_connection_test_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("última prueba de conexión"),
    )
    last_connection_test_ok = models.BooleanField(
        null=True,
        blank=True,
        verbose_name=_("última prueba exitosa"),
    )
    error_message = models.TextField(
        blank=True, default="", verbose_name=_("último error")
    )

    connected_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("conectado el")
    )
    paused_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("pausado el")
    )
    disconnected_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("desconectado el")
    )

    class Meta:
        app_label = "woocommerce"
        db_table = "woo_ecommerce_connection"
        verbose_name = _("conexión e-commerce")
        verbose_name_plural = _("conexiones e-commerce")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []

    def __str__(self) -> str:
        return f"EcommerceConnection({self.platform}, {self.status})"

    @classmethod
    def get_singleton(cls) -> "EcommerceConnection | None":
        return cls.objects.order_by("id").first()

    @classmethod
    def get_or_create_singleton(cls) -> "EcommerceConnection":
        conn = cls.get_singleton()
        if conn:
            return conn
        return cls.objects.create()

    def set_credentials(self, credentials: dict) -> None:
        self.credentials_encrypted = encrypt_credentials(credentials)

    def get_credentials(self) -> dict:
        return decrypt_credentials(self.credentials_encrypted)

    def set_webhook_secret(self, secret: str) -> None:
        self.webhook_secret_encrypted = encrypt_credentials({"secret": secret})

    def get_webhook_secret(self) -> str:
        data = decrypt_credentials(self.webhook_secret_encrypted)
        return str(data.get("secret") or "")

    def mark_connected(self) -> None:
        self.status = EcommerceConnectionStatus.ACTIVE
        self.connected_at = timezone.now()
        self.paused_at = None
        self.error_message = ""

    def mark_paused(self) -> None:
        self.status = EcommerceConnectionStatus.PAUSED
        self.paused_at = timezone.now()

    def mark_disconnected(self) -> None:
        self.status = EcommerceConnectionStatus.DISCONNECTED
        self.disconnected_at = timezone.now()
        self.credentials_encrypted = ""
        self.webhook_secret_encrypted = ""
        self.store_url = ""

    def is_operational(self) -> bool:
        return self.status == EcommerceConnectionStatus.ACTIVE and bool(self.store_url)
