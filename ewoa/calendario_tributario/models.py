from django.db import models
from django.utils.translation import gettext_lazy as _


class TipoObligacion(models.TextChoices):
    RENTA_GRANDES = "renta_grandes_contribuyentes", _("Renta grandes contribuyentes")
    RENTA_JURIDICAS = "renta_personas_juridicas", _("Renta personas jurídicas")
    RENTA_NATURALES = "renta_personas_naturales", _("Renta personas naturales")
    IVA_BIMESTRAL = "iva_bimestral", _("IVA bimestral")
    IVA_CUATRIMESTRAL = "iva_cuatrimestral", _("IVA cuatrimestral")
    RETEFUENTE_DECL = "retefuente_declaracion", _("Retefuente declaración")
    EXOGENA_GRANDES = "exogena_grandes_contribuyentes", _(
        "Exógena grandes contribuyentes"
    )
    EXOGENA_JUR_NAT = (
        "exogena_juridicas_naturales",
        _("Exógena jurídicas y naturales"),
    )
    NOMINA_ELECTRONICA = "nomina_electronica", _("Nómina electrónica")


class CriterioDigito(models.TextChoices):
    ULTIMO_DIGITO = "ultimo_digito", _("Último dígito")
    RANGO_DOS_DIGITOS = "rango_ultimos_dos_digitos", _("Rango últimos dos dígitos")
    NINGUNO = "ninguno", _("Ninguno")


class CtuCalendarioAnio(models.Model):
    anio = models.PositiveSmallIntegerField(_("año"), unique=True)
    pais = models.CharField(_("país"), max_length=2, default="CO")
    schema_version = models.PositiveSmallIntegerField(default=1)
    fuente = models.TextField(_("fuente"), blank=True, default="")
    publicado = models.BooleanField(_("publicado"), default=False)
    actualizado_en = models.DateTimeField(auto_now=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ctu_calendario_anio"
        verbose_name = _("calendario tributario (año)")
        verbose_name_plural = _("calendarios tributarios por año")
        ordering = ["-anio"]

    def __str__(self) -> str:
        return str(self.anio)


class CtuObligacionGrupo(models.Model):
    calendario_anio = models.ForeignKey(
        CtuCalendarioAnio,
        on_delete=models.CASCADE,
        related_name="obligacion_grupos",
    )
    tipo = models.CharField(max_length=40, choices=TipoObligacion.choices)
    criterio_tipo = models.CharField(max_length=32, choices=CriterioDigito.choices)
    anio_gravable = models.PositiveSmallIntegerField(null=True, blank=True)
    documento = models.CharField(max_length=20, blank=True, default="")
    regla = models.TextField(blank=True, default="")
    periodicidad = models.CharField(max_length=40, blank=True, default="")

    class Meta:
        db_table = "ctu_obligacion_grupo"
        constraints = [
            models.UniqueConstraint(
                fields=["calendario_anio", "tipo"],
                name="ctu_obligacion_grupo_anio_tipo_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.calendario_anio.anio} — {self.tipo}"


class CtuObligacionPeriodo(models.Model):
    obligacion_grupo = models.ForeignKey(
        CtuObligacionGrupo,
        on_delete=models.CASCADE,
        related_name="periodos",
    )
    numero = models.PositiveSmallIntegerField(null=True, blank=True)
    codigo = models.CharField(max_length=10, blank=True, default="")
    etiqueta = models.CharField(max_length=100)
    mes_presentacion = models.PositiveSmallIntegerField(null=True, blank=True)
    anio_presentacion = models.PositiveSmallIntegerField(null=True, blank=True)
    mes_obligacion = models.PositiveSmallIntegerField(null=True, blank=True)
    mes_nomina = models.PositiveSmallIntegerField(null=True, blank=True)
    anio_nomina = models.PositiveSmallIntegerField(null=True, blank=True)
    periodo_desde = models.DateField(null=True, blank=True)
    periodo_hasta = models.DateField(null=True, blank=True)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "ctu_obligacion_periodo"
        ordering = ["orden", "id"]


class CtuVencimiento(models.Model):
    obligacion_grupo = models.ForeignKey(
        CtuObligacionGrupo,
        on_delete=models.CASCADE,
        related_name="vencimientos_grupo",
    )
    obligacion_periodo = models.ForeignKey(
        CtuObligacionPeriodo,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="vencimientos",
    )
    digito = models.PositiveSmallIntegerField(null=True, blank=True)
    digitos_desde = models.CharField(max_length=2, blank=True, default="")
    digitos_hasta = models.CharField(max_length=2, blank=True, default="")
    fecha = models.DateField()

    class Meta:
        db_table = "ctu_vencimiento"
        indexes = [
            models.Index(fields=["fecha"], name="ctu_vencimiento_fecha_idx"),
        ]


class CtuRetefuenteBaseTarifa(models.Model):
    calendario_anio = models.ForeignKey(
        CtuCalendarioAnio,
        on_delete=models.CASCADE,
        related_name="retefuente_bases",
    )
    codigo = models.CharField(max_length=80)
    concepto = models.TextField()
    declarante = models.BooleanField(null=True, blank=True)
    base_minima_uvt = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    base_minima_pesos = models.BigIntegerField(default=0)
    porcentaje_retencion = models.DecimalField(max_digits=6, decimal_places=3)
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "ctu_retefuente_base_tarifa"
        constraints = [
            models.UniqueConstraint(
                fields=["calendario_anio", "codigo"],
                name="ctu_retefuente_base_codigo_uniq",
            )
        ]
        ordering = ["orden", "id"]


class CtuCifraIndicador(models.Model):
    calendario_anio = models.ForeignKey(
        CtuCalendarioAnio,
        on_delete=models.CASCADE,
        related_name="cifra_indicadores",
    )
    anio_cifras = models.PositiveSmallIntegerField()
    clave = models.CharField(max_length=40)
    valor = models.DecimalField(max_digits=18, decimal_places=4)

    class Meta:
        db_table = "ctu_cifra_indicador"
        constraints = [
            models.UniqueConstraint(
                fields=["calendario_anio", "anio_cifras", "clave"],
                name="ctu_cifra_indicador_uniq",
            )
        ]


class CtuCifraRecargoLaboral(models.Model):
    calendario_anio = models.ForeignKey(
        CtuCalendarioAnio,
        on_delete=models.CASCADE,
        related_name="cifra_recargos",
    )
    anio_cifras = models.PositiveSmallIntegerField()
    codigo = models.CharField(max_length=80)
    nombre = models.CharField(max_length=200)
    porcentaje_recargo = models.DecimalField(max_digits=6, decimal_places=2)
    factor = models.DecimalField(max_digits=8, decimal_places=4)
    horario_desde = models.TimeField(null=True, blank=True)
    horario_hasta = models.TimeField(null=True, blank=True)
    nota = models.TextField(blank=True, default="")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "ctu_cifra_recargo_laboral"
        constraints = [
            models.UniqueConstraint(
                fields=["calendario_anio", "anio_cifras", "codigo"],
                name="ctu_cifra_recargo_codigo_uniq",
            )
        ]
        ordering = ["orden", "id"]
