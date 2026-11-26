"""Extracto bancario CxC: ejecuciones y movimientos identificados."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class CxcExtractoBancarioEjecucion(models.Model):
    """Registro por cada carga y procesamiento de extracto bancario."""

    ESTADO_PROCESANDO = "procesando"
    ESTADO_LISTO = "listo"
    ESTADO_ERROR = "error"

    ESTADO_CHOICES = (
        (ESTADO_PROCESANDO, _("Procesando")),
        (ESTADO_LISTO, _("Listo")),
        (ESTADO_ERROR, _("Error")),
    )

    created_at = models.DateTimeField(_("fecha registro"), auto_now_add=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cxc_extractos_bancarios",
        verbose_name=_("usuario"),
    )
    nombre_archivo = models.CharField(_("nombre archivo"), max_length=255)
    tipo_archivo = models.CharField(_("tipo archivo"), max_length=10)
    estado = models.CharField(
        _("estado"),
        max_length=20,
        choices=ESTADO_CHOICES,
        default=ESTADO_PROCESANDO,
    )
    error_mensaje = models.TextField(_("mensaje error"), null=True, blank=True)
    bodega_id = models.PositiveIntegerField(_("bodega"))
    forma_pago = models.ForeignKey(
        "inventory.FormaDePago",
        on_delete=models.RESTRICT,
        related_name="cxc_extractos_bancarios",
        verbose_name=_("forma de pago"),
    )
    cuenta_bancaria_caja = models.ForeignKey(
        "cxc.CuentaBancariaCaja",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="extractos_bancarios",
        verbose_name=_("cuenta bancaria"),
    )
    total_movimientos = models.PositiveIntegerField(_("total movimientos"), default=0)
    total_creditos = models.PositiveIntegerField(_("total créditos"), default=0)
    total_propuestas = models.PositiveIntegerField(_("total propuestas"), default=0)
    total_sin_coincidencia = models.PositiveIntegerField(
        _("total sin coincidencia"),
        default=0,
    )
    total_ambiguas = models.PositiveIntegerField(_("total ambiguas"), default=0)
    total_aprobadas = models.PositiveIntegerField(_("total aprobadas"), default=0)
    total_rechazadas = models.PositiveIntegerField(_("total rechazadas"), default=0)

    class Meta:
        app_label = "cxc"
        verbose_name = _("extracto bancario CxC")
        verbose_name_plural = _("extractos bancarios CxC")
        db_table = "cce_extracto_bancario_ejecucion"
        ordering = ("-id",)

    def __str__(self) -> str:
        return f"Extracto {self.nombre_archivo} ({self.estado})"


class CxcExtractoBancarioMovimiento(models.Model):
    """Movimiento de crédito extraído del extracto y su estado de conciliación."""

    ESTADO_SIN_COINCIDENCIA = "sin_coincidencia"
    ESTADO_PROPUESTA = "propuesta"
    ESTADO_AMBIGUA = "ambigua"
    ESTADO_APROBADA = "aprobada"
    ESTADO_RECHAZADA = "rechazada"
    ESTADO_ASIGNADA_MANUAL = "asignada_manual"

    ESTADO_CHOICES = (
        (ESTADO_SIN_COINCIDENCIA, _("Sin coincidencia")),
        (ESTADO_PROPUESTA, _("Propuesta")),
        (ESTADO_AMBIGUA, _("Ambigua")),
        (ESTADO_APROBADA, _("Aprobada")),
        (ESTADO_RECHAZADA, _("Rechazada")),
        (ESTADO_ASIGNADA_MANUAL, _("Asignada manual")),
    )

    ejecucion = models.ForeignKey(
        CxcExtractoBancarioEjecucion,
        on_delete=models.CASCADE,
        related_name="movimientos",
        verbose_name=_("ejecución"),
    )
    linea_numero = models.PositiveIntegerField(_("línea"))
    fecha = models.DateField(_("fecha movimiento"))
    valor = models.DecimalField(
        _("valor crédito"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    descripcion = models.TextField(_("descripción"), blank=True, default="")
    estado = models.CharField(
        _("estado"),
        max_length=30,
        choices=ESTADO_CHOICES,
        default=ESTADO_SIN_COINCIDENCIA,
    )
    documento_cxc = models.ForeignKey(
        "cxc.DocumentoCxc",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extracto_movimientos",
        verbose_name=_("factura CxC"),
    )
    candidatos = models.JSONField(_("candidatos"), default=list, blank=True)
    recibo_caja = models.ForeignKey(
        "cxc.ReciboCaja",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="extracto_movimientos",
        verbose_name=_("recibo de caja"),
    )

    class Meta:
        app_label = "cxc"
        verbose_name = _("movimiento extracto bancario CxC")
        verbose_name_plural = _("movimientos extracto bancario CxC")
        db_table = "cce_extracto_bancario_movimiento"
        ordering = ("linea_numero",)

    def __str__(self) -> str:
        return f"Mov {self.linea_numero} {self.fecha} {self.valor} ({self.estado})"
