"""
Intento / resultado de pago Wompi ligado a un pedido QR (BD tenant).
"""

from __future__ import annotations

from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _


class QrPagoWompiEstadoChoices(models.TextChoices):
    PENDIENTE = "PENDIENTE", _("Pendiente")
    APROBADO = "APROBADO", _("Aprobado")
    RECHAZADO = "RECHAZADO", _("Rechazado")
    ERROR = "ERROR", _("Error")
    CANCELADO = "CANCELADO", _("Cancelado")


class QrPagoWompi(models.Model):
    """
    Una referencia de checkout Wompi por intento de pago QR.

    Tabla: pos_qr_pago_wompi
    """

    referencia = models.CharField(
        _("referencia Wompi"),
        max_length=64,
        unique=True,
        db_index=True,
    )
    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.RESTRICT,
        related_name="pagos_qr_wompi",
        verbose_name=_("documento"),
    )
    mesa_id = models.PositiveIntegerField(_("mesa id"), db_index=True)
    token = models.CharField(
        _("token QR de mesa"),
        max_length=64,
        db_index=True,
        help_text=_("Token público usado al iniciar el checkout (liga mesa/sesión)."),
    )
    amount_in_cents = models.PositiveBigIntegerField(_("monto en centavos"))
    propina = models.DecimalField(
        _("propina (COP)"),
        max_digits=18,
        decimal_places=2,
        default=Decimal("0"),
    )
    currency = models.CharField(_("moneda"), max_length=3, default="COP")
    estado = models.CharField(
        _("estado"),
        max_length=20,
        choices=QrPagoWompiEstadoChoices.choices,
        default=QrPagoWompiEstadoChoices.PENDIENTE,
        db_index=True,
    )
    wompi_transaction_id = models.CharField(
        _("id transacción Wompi"),
        max_length=64,
        blank=True,
        default="",
        db_index=True,
    )
    status_message = models.CharField(
        _("mensaje de estado"),
        max_length=500,
        blank=True,
        default="",
    )
    datos_evento = models.JSONField(
        _("último evento / consulta"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    aprobado_en = models.DateTimeField(_("aprobado en"), null=True, blank=True)

    class Meta:
        app_label = "pos_qr"
        verbose_name = _("pago QR Wompi")
        verbose_name_plural = _("pagos QR Wompi")
        db_table = "pos_qr_pago_wompi"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["documento", "estado"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["wompi_transaction_id"],
                condition=~models.Q(wompi_transaction_id=""),
                name="uniq_qr_pago_wompi_tx_id_nonempty",
            ),
        ]

    def __str__(self) -> str:
        return f"QrPagoWompi({self.referencia}, {self.estado})"
