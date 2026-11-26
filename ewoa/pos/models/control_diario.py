from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.inventory.models.bodega import Bodega


@auditlog.register()
class PosControlDiario(models.Model):
    """Control diario de apertura/cierre por bodega (POS)."""

    fecha = models.DateField(_("fecha"), db_index=True)
    bodega = models.ForeignKey(
        to=Bodega,
        on_delete=models.RESTRICT,
        related_name="pos_controles_diarios",
        verbose_name=_("bodega"),
    )
    esta_aperturado = models.BooleanField(_("está aperturado"), default=False)
    fecha_hora_aperturado = models.DateTimeField(
        _("fecha y hora aperturado"),
        null=True,
        blank=True,
    )
    fecha_hora_cerrado = models.DateTimeField(
        _("fecha y hora cerrado"),
        null=True,
        blank=True,
    )
    usuario_aperturo = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="pos_controles_diarios_apertura",
        verbose_name=_("usuario aperturó"),
    )
    usuario_cerro = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="pos_controles_diarios_cierre",
        verbose_name=_("usuario cerró"),
    )
    base_inicial = models.DecimalField(
        _("base inicial"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
    )
    efectivo_contado = models.DecimalField(
        _("efectivo contado al cierre"),
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
    )
    conteo_denominaciones = models.JSONField(
        _("conteo por denominación al cierre"),
        null=True,
        blank=True,
        default=None,
    )

    class Meta:
        app_label = "pos"
        verbose_name = _("control diario POS")
        verbose_name_plural = _("controles diarios POS")
        db_table = "pos_control_diario"
        ordering = ["-fecha", "bodega_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["fecha", "bodega"],
                name="pos_control_diario_fecha_bodega_uniq",
            ),
        ]
        permissions = [
            (
                "abrir_dia_poscontroldiario",
                _("Puede aperturar día operativo POS"),
            ),
            (
                "cerrar_dia_poscontroldiario",
                _("Puede cerrar día operativo POS"),
            ),
            (
                "reaperturar_dia_poscontroldiario",
                _("Puede reaperturar día operativo POS"),
            ),
            (
                "cuadre_caja_poscontroldiario",
                _("Puede consultar cuadre de caja POS"),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.fecha} — {self.bodega_id}"
