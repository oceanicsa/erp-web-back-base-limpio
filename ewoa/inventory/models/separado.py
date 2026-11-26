"""Modelos de datos para Separados (compromiso de inventario y abonos)."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.inventory.constants.separado_constants import (
    EstadoInventarioCompromisoChoices,
    MotivoLiberacionCompromisoChoices,
)

User = get_user_model()


@auditlog.register()
class DocumentoInventarioCompromiso(models.Model):
    """Cantidad apartada por línea de un separado (no mueve stock físico)."""

    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.CASCADE,
        related_name="inventario_compromisos",
    )
    documento_item = models.OneToOneField(
        "inventory.DocumentoItem",
        on_delete=models.CASCADE,
        related_name="inventario_compromiso",
    )
    producto = models.ForeignKey(
        "inventory.Producto",
        on_delete=models.RESTRICT,
        related_name="inventario_compromisos",
    )
    bodega = models.ForeignKey(
        "inventory.Bodega",
        on_delete=models.RESTRICT,
        related_name="inventario_compromisos",
    )
    cantidad = models.DecimalField(
        max_digits=21,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    estado = models.CharField(
        max_length=1,
        choices=EstadoInventarioCompromisoChoices.choices,
        default=EstadoInventarioCompromisoChoices.ACTIVO,
    )
    motivo_liberacion = models.CharField(
        max_length=4,
        choices=MotivoLiberacionCompromisoChoices.choices,
        blank=True,
        default="",
    )
    fecha_compromiso = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "inventory"
        db_table = "inm_documento_inventario_compromiso"
        verbose_name = _("compromiso de inventario (separado)")
        verbose_name_plural = _("compromisos de inventario (separado)")
        indexes = [
            models.Index(fields=["producto", "bodega", "estado"]),
            models.Index(fields=["documento", "estado"]),
        ]

    def __str__(self) -> str:
        return (
            f"Compromiso doc={self.documento_id} "
            f"prod={self.producto_id} qty={self.cantidad}"
        )


@auditlog.register()
class TipoDocumentoGeneracionDestino(models.Model):
    """Tipos de documento destino permitidos al cerrar un separado (convertir a)."""

    tipo_documento_origen = models.ForeignKey(
        "inventory.TipoDocumento",
        on_delete=models.CASCADE,
        related_name="generacion_destinos_permitidos",
    )
    tipo_documento_destino = models.ForeignKey(
        "inventory.TipoDocumento",
        on_delete=models.CASCADE,
        related_name="generacion_origenes_que_apuntan_aqui",
    )

    class Meta:
        app_label = "inventory"
        db_table = "inp_tipo_documento_generacion_destino"
        verbose_name = _("tipo documento destino de generación")
        verbose_name_plural = _("tipos documento destino de generación")
        unique_together = [("tipo_documento_origen", "tipo_documento_destino")]


@auditlog.register()
class DocumentoSeparadoAbono(models.Model):
    """Abono parcial sobre un separado (anticipo de cliente; no es venta)."""

    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.RESTRICT,
        related_name="separado_abonos",
    )
    bodega = models.ForeignKey(
        "inventory.Bodega",
        on_delete=models.RESTRICT,
        related_name="separado_abonos",
        null=True,
        blank=True,
    )
    fecha = models.DateField(
        _("Fecha operativa del abono"),
        null=True,
        blank=True,
    )
    forma_pago = models.ForeignKey(
        "inventory.FormaDePago",
        on_delete=models.RESTRICT,
        related_name="separado_abonos",
    )
    valor = models.DecimalField(
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    numero_recibo = models.CharField(max_length=40, db_index=True)
    usuario = models.ForeignKey(
        User,
        on_delete=models.RESTRICT,
        related_name="separado_abonos_registrados",
    )
    anulado = models.BooleanField(default=False)
    abono_reverso_de = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reversos",
    )
    observacion = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "inventory"
        db_table = "inm_documento_separado_abono"
        verbose_name = _("abono de separado")
        verbose_name_plural = _("abonos de separado")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["documento", "anulado"]),
        ]
