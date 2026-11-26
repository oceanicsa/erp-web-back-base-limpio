# pylint: disable=duplicate-code
import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel


class TipoExcepcionPrestamo(models.TextChoices):
    NO_DESCONTAR = "no_descontar", _("No descontar")
    ABONO_PRIMA = "abono_prima", _("Abono en prima")
    ABONO_CESANTIAS = "abono_cesantias", _("Abono en cesantías")


class ModoEmbargo(models.TextChoices):
    PORCENTAJE = "porcentaje", _("Porcentaje")
    FIJO = "fijo", _("Valor fijo")


@auditlog.register()
class Prestamo(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="prestamos",
    )
    monto = models.DecimalField(
        _("monto"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    saldo = models.DecimalField(
        _("saldo"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0"))],
    )
    cuota = models.DecimalField(
        _("cuota"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    fecha_inicio = models.DateField(
        _("fecha de inicio"),
        null=True,
        blank=True,
    )
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("préstamo")
        verbose_name_plural = _("préstamos")
        ordering = ["id"]
        db_table = "nop_prestamo"

    def __str__(self) -> str:
        return f"Préstamo {self.pk} empleado {self.empleado_id}"


@auditlog.register()
class PrestamoPeriodo(TimestampedModel):
    prestamo = models.ForeignKey(
        Prestamo,
        on_delete=models.CASCADE,
        verbose_name=_("préstamo"),
        related_name="excepciones",
    )
    anio = models.PositiveSmallIntegerField(_("año"))
    mes = models.PositiveSmallIntegerField(_("mes"))
    tipo = models.CharField(
        _("tipo"),
        max_length=20,
        choices=TipoExcepcionPrestamo.choices,
    )
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("excepción de préstamo")
        verbose_name_plural = _("excepciones de préstamo")
        db_table = "nop_prestamo_periodo"
        constraints = [
            models.UniqueConstraint(
                fields=["prestamo", "anio", "mes"],
                name="nop_prestamo_periodo_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.prestamo_id} {self.anio}-{self.mes:02d} {self.tipo}"


@auditlog.register()
class Embargo(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="embargos",
    )
    modo = models.CharField(
        _("modo"),
        max_length=20,
        choices=ModoEmbargo.choices,
    )
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    prioridad = models.PositiveSmallIntegerField(_("prioridad"), default=1)
    beneficiario = models.ForeignKey(
        "common.Tercero",
        on_delete=models.PROTECT,
        verbose_name=_("beneficiario"),
        related_name="embargos_nomina",
    )
    saldo_pendiente = models.DecimalField(
        _("saldo pendiente"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("embargo")
        verbose_name_plural = _("embargos")
        ordering = ["prioridad", "id"]
        db_table = "nop_embargo"

    def __str__(self) -> str:
        return f"Embargo {self.pk} empleado {self.empleado_id}"


@auditlog.register()
class NominaDeduccionAplicada(TimestampedModel):
    detalle = models.ForeignKey(
        "nomina.NominaDetalle",
        on_delete=models.CASCADE,
        verbose_name=_("detalle"),
        related_name="deducciones_aplicadas",
    )
    prestamo = models.ForeignKey(
        Prestamo,
        on_delete=models.PROTECT,
        verbose_name=_("préstamo"),
        related_name="aplicaciones",
        null=True,
        blank=True,
    )
    embargo = models.ForeignKey(
        Embargo,
        on_delete=models.PROTECT,
        verbose_name=_("embargo"),
        related_name="aplicaciones",
        null=True,
        blank=True,
    )
    valor = models.DecimalField(
        _("valor descontado"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0"))],
    )
    saldo_antes = models.DecimalField(_("saldo antes"), max_digits=20, decimal_places=6)
    saldo_despues = models.DecimalField(
        _("saldo después"), max_digits=20, decimal_places=6
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("deducción aplicada")
        verbose_name_plural = _("deducciones aplicadas")
        db_table = "nop_deduccion_aplicada"

    def __str__(self) -> str:
        return f"Deducción {self.pk} detalle {self.detalle_id}"
