"""Modelos de egreso/pago CxP y sus detalles."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento

_MIN_VALOR_POSITIVO = Decimal("0.000001")


class TipoDocumentoEgresoChoices(models.IntegerChoices):
    PAGO_EGRESO = 1, _("pago/egreso")
    NOTA_CREDITO = 2, _("nota crédito")


class EstadoInterfazContabilidadChoices(models.IntegerChoices):
    """Mismos valores que inventario (HU-CTB-002)."""

    SIN_INTERFAZAR = 0, _("Sin interfazar")
    INTERFAZADO = 1, _("Interfazado")
    PENDIENTE_CONTABILIDAD = 2, _("Pendiente contabilidad")
    EN_PROCESO = 5, _("En proceso interfaz")


@auditlog.register()
class EgresoPago(models.Model):
    """Cabecera de egreso/pago CxP."""

    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        related_name="cxp_egresos_pago",
        verbose_name=_("bodega"),
        null=False,
    )
    tipo_documento_egreso = models.PositiveSmallIntegerField(
        _("tipo documento egreso"),
        choices=TipoDocumentoEgresoChoices.choices,
        null=False,
    )
    numero_egreso = models.PositiveIntegerField(_("número egreso"), null=False)
    fecha = models.DateField(_("fecha"), null=False)
    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.RESTRICT,
        related_name="cxp_egresos_pago",
        verbose_name=_("tercero"),
        null=False,
    )
    descripcion = models.CharField(
        _("descripción"), max_length=255, blank=True, default=""
    )
    anulado = models.BooleanField(_("anulado"), default=False)
    valor_anticipo_aplicado = models.DecimalField(
        _("valor anticipo aplicado"),
        max_digits=20,
        decimal_places=6,
        null=False,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_excedente = models.DecimalField(
        _("valor excedente"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    excedente_es_anticipo = models.BooleanField(
        _("excedente es anticipo"), default=False
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        related_name="cxp_egresos_pago",
        verbose_name=_("usuario"),
    )
    estado_interfaz_contabilidad = models.PositiveSmallIntegerField(
        _("estado interfaz contabilidad"),
        choices=EstadoInterfazContabilidadChoices.choices,
        default=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "cxp"
        db_table = "cpm_egreso_pago"
        verbose_name = _("egreso pago CxP")
        verbose_name_plural = _("egresos pago CxP")
        constraints = [
            models.UniqueConstraint(
                fields=("bodega", "tipo_documento_egreso", "numero_egreso"),
                name="cxp_uq_egreso_bodega_tipo_numero",
            )
        ]
        ordering = ["-fecha", "bodega", "tipo_documento_egreso", "numero_egreso"]

    def __str__(self) -> str:
        return (
            f"Egreso {self.bodega_id}-{self.tipo_documento_egreso}-{self.numero_egreso}"
        )


@auditlog.register()
class EgresoCuentaBancaria(models.Model):
    """Detalle de pago del egreso: forma de pago (tesorería) y banco opcional (dispersión)."""

    egreso_pago = models.ForeignKey(
        EgresoPago,
        on_delete=models.CASCADE,
        related_name="cuentas_bancarias",
        verbose_name=_("egreso pago"),
        db_index=True,
    )
    forma_pago = models.ForeignKey(
        "inventory.FormaDePago",
        on_delete=models.RESTRICT,
        related_name="cxp_egresos_detalle",
        verbose_name=_("forma de pago"),
        null=True,
        blank=True,
    )
    cuenta_bancaria_caja = models.ForeignKey(
        "cxc.CuentaBancariaCaja",
        on_delete=models.RESTRICT,
        related_name="cxp_egresos_detalle",
        verbose_name=_("cuenta bancaria / caja"),
        null=True,
        blank=True,
    )
    valor_pagado = models.DecimalField(
        _("valor pagado"),
        max_digits=20,
        decimal_places=6,
        null=False,
        validators=[MinValueValidator(_MIN_VALOR_POSITIVO)],
    )

    class Meta:
        app_label = "cxp"
        db_table = "cpm_egreso_cuenta_bancaria"
        verbose_name = _("egreso cuenta bancaria CxP")
        verbose_name_plural = _("egresos cuenta bancaria CxP")
        constraints = [
            models.UniqueConstraint(
                fields=("egreso_pago", "cuenta_bancaria_caja"),
                condition=models.Q(cuenta_bancaria_caja__isnull=False),
                name="cxp_uq_egreso_cuenta_bancaria",
            ),
            models.UniqueConstraint(
                fields=("egreso_pago", "forma_pago"),
                condition=models.Q(forma_pago__isnull=False),
                name="cxp_uq_egreso_forma_pago",
            ),
        ]
        ordering = ["egreso_pago", "id"]

    def __str__(self) -> str:
        return f"{self.egreso_pago_id} — {self.valor_pagado}"


@auditlog.register()
class EgresoObligacionPagada(models.Model):
    """Detalle de obligaciones pagadas por egreso CxP."""

    egreso_pago = models.ForeignKey(
        EgresoPago,
        on_delete=models.CASCADE,
        related_name="obligaciones_pagadas",
        verbose_name=_("egreso pago"),
        db_index=True,
        null=False,
    )
    documento = models.ForeignKey(
        Documento,
        on_delete=models.RESTRICT,
        related_name="egresos_obligacion_pagada",
        verbose_name=_("documento"),
        null=False,
    )
    valor_pagado = models.DecimalField(
        _("valor pagado"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(_MIN_VALOR_POSITIVO)],
    )
    valor_descuento = models.DecimalField(
        _("valor descuento"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_retefuente = models.DecimalField(
        _("valor retefuente"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_reteica = models.DecimalField(
        _("valor reteica"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    ajuste_al_peso = models.DecimalField(
        _("ajuste al peso"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )

    class Meta:
        app_label = "cxp"
        db_table = "cpm_egreso_obligacion_pagada"
        verbose_name = _("egreso obligación pagada CxP")
        verbose_name_plural = _("egresos obligación pagada CxP")
        constraints = [
            models.UniqueConstraint(
                fields=("egreso_pago", "documento"),
                name="cxp_uq_egreso_obligacion_pagada",
            )
        ]
        ordering = ["egreso_pago", "id"]

    def __str__(self) -> str:
        return f"{self.egreso_pago_id} -> doc {self.documento_id}"
