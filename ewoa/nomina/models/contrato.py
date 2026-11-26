from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.nomina.models.catalogos import TimestampedModel


class TipoSalarioChoices(models.TextChoices):
    FIJO = "Fijo", _("Fijo")
    VARIABLE = "Variable", _("Variable")
    INTEGRAL = "Integral", _("Integral")


class TipoCuentaBancariaChoices(models.TextChoices):
    AHORROS = "A", _("Ahorros")
    CORRIENTE = "C", _("Corriente")


class EstadoContratoChoices(models.TextChoices):
    ACTIVO = "Activo", _("Activo")
    RETIRADO = "Retirado", _("Retirado")
    SUSPENDIDO = "Suspendido", _("Suspendido")


@auditlog.register()
class ContratoEmpleado(TimestampedModel):
    numero_contrato = models.CharField(
        _("número de contrato"),
        max_length=20,
        unique=True,
        db_index=True,
    )
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        verbose_name=_("empleado"),
        related_name="contratos",
    )
    fecha_ingreso = models.DateField(_("fecha de ingreso"))
    fecha_vencimiento = models.DateField(
        _("fecha de vencimiento"), null=True, blank=True
    )
    fecha_retiro = models.DateField(_("fecha de retiro"), null=True, blank=True)
    tipo_nomina = models.ForeignKey(
        "nomina.TipoNomina",
        on_delete=models.PROTECT,
        verbose_name=_("tipo de nómina"),
        related_name="contratos",
    )
    tipo_contrato = models.ForeignKey(
        "nomina.TipoContrato",
        on_delete=models.PROTECT,
        verbose_name=_("tipo de contrato"),
        related_name="contratos",
    )
    tipo_cotizante = models.ForeignKey(
        "nomina.TipoCotizante",
        on_delete=models.PROTECT,
        verbose_name=_("tipo cotizante"),
        related_name="contratos",
    )
    sub_tipo_cotizante = models.ForeignKey(
        "nomina.SubTipoCotizante",
        on_delete=models.PROTECT,
        verbose_name=_("subtipo cotizante"),
        related_name="contratos",
        null=True,
        blank=True,
    )
    centro_costo = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.PROTECT,
        verbose_name=_("centro de costo"),
        related_name="contratos_nomina",
        null=True,
        blank=True,
    )
    ciudad_laboral = models.ForeignKey(
        "common.Ciudad",
        on_delete=models.PROTECT,
        verbose_name=_("ciudad laboral"),
        related_name="contratos_laborales",
        null=True,
        blank=True,
    )
    tipo_salario = models.CharField(
        _("tipo de salario"),
        max_length=12,
        choices=TipoSalarioChoices.choices,
    )
    salario_basico = models.DecimalField(
        _("salario básico"),
        max_digits=18,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    posee_salario_minimo = models.BooleanField(_("posee salario mínimo"), default=False)
    modalidad_remoto = models.BooleanField(_("modalidad remoto"), default=False)
    banco = models.ForeignKey(
        "cxc.BancoCaja",
        on_delete=models.PROTECT,
        verbose_name=_("banco"),
        related_name="contratos_nomina",
        null=True,
        blank=True,
    )
    cuenta_bancaria = models.CharField(
        _("cuenta bancaria"), max_length=20, blank=True, default=""
    )
    tipo_cuenta = models.CharField(
        _("tipo de cuenta"),
        max_length=1,
        choices=TipoCuentaBancariaChoices.choices,
        blank=True,
        default="",
    )
    forma_pago = models.ForeignKey(
        "inventory.FormaDePago",
        on_delete=models.PROTECT,
        verbose_name=_("forma de pago"),
        related_name="contratos_nomina",
        null=True,
        blank=True,
    )
    medio_pago = models.ForeignKey(
        "inventory.MedioPagoDian",
        on_delete=models.PROTECT,
        verbose_name=_("medio de pago DIAN"),
        related_name="contratos_nomina",
        null=True,
        blank=True,
    )
    entidad_eps = models.ForeignKey(
        "nomina.EntidadNomina",
        on_delete=models.PROTECT,
        verbose_name=_("EPS"),
        related_name="contratos_eps",
        null=True,
        blank=True,
    )
    entidad_afp = models.ForeignKey(
        "nomina.EntidadNomina",
        on_delete=models.PROTECT,
        verbose_name=_("AFP"),
        related_name="contratos_afp",
        null=True,
        blank=True,
    )
    entidad_cesantia = models.ForeignKey(
        "nomina.EntidadNomina",
        on_delete=models.PROTECT,
        verbose_name=_("fondo de cesantías"),
        related_name="contratos_cesantia",
        null=True,
        blank=True,
    )
    entidad_ccf = models.ForeignKey(
        "nomina.EntidadNomina",
        on_delete=models.PROTECT,
        verbose_name=_("caja de compensación"),
        related_name="contratos_ccf",
        null=True,
        blank=True,
    )
    entidad_arl = models.ForeignKey(
        "nomina.EntidadNomina",
        on_delete=models.PROTECT,
        verbose_name=_("ARL"),
        related_name="contratos_arl",
        null=True,
        blank=True,
    )
    riesgo_arl = models.ForeignKey(
        "nomina.RiesgoArl",
        on_delete=models.PROTECT,
        verbose_name=_("riesgo ARL"),
        related_name="contratos",
        null=True,
        blank=True,
    )
    cargo = models.ForeignKey(
        "nomina.Cargo",
        on_delete=models.PROTECT,
        verbose_name=_("cargo"),
        related_name="contratos",
        null=True,
        blank=True,
    )
    sabado_habil = models.BooleanField(_("sábado hábil"), default=False)
    estado_contrato = models.CharField(
        _("estado del contrato"),
        max_length=12,
        choices=EstadoContratoChoices.choices,
        default=EstadoContratoChoices.ACTIVO,
        db_index=True,
    )
    retiro_motivo = models.ForeignKey(
        "nomina.RetiroMotivo",
        on_delete=models.PROTECT,
        verbose_name=_("motivo de retiro"),
        related_name="contratos",
        null=True,
        blank=True,
    )
    observaciones = models.TextField(_("observaciones"), blank=True, default="")
    contrato_pdf = models.TextField(
        _("contrato PDF"), blank=True, null=True, default=None
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("contrato de empleado")
        verbose_name_plural = _("contratos de empleado")
        ordering = ["-fecha_ingreso", "-id"]
        db_table = "nop_contrato_empleado"
        constraints = [
            models.UniqueConstraint(
                fields=["empleado"],
                condition=models.Q(estado_contrato="Activo"),
                name="nop_contrato_un_activo_por_empleado",
            )
        ]

    def __str__(self):
        return f"{self.numero_contrato} - {self.empleado}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="numero_contrato",
                titulo="Número",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="empleado.nombre_completo",
                titulo="Empleado",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="fecha_ingreso",
                titulo="Ingreso",
                ancho_porcentaje=12,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="tipo_nomina.descripcion",
                titulo="Tipo nómina",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="salario_basico",
                titulo="Salario básico",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="estado_contrato",
                titulo="Estado",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cargo.descripcion",
                titulo="Cargo",
                ancho_porcentaje=16,
            ),
        ]

    class MetaForm:
        fields = {
            "empleado": {"posicion": 1, "row": 1, "cols": 6},
            "fecha_ingreso": {"posicion": 2, "row": 1, "cols": 3},
            "fecha_vencimiento": {"posicion": 3, "row": 1, "cols": 3},
            "tipo_nomina": {"posicion": 4, "row": 2, "cols": 4},
            "tipo_contrato": {"posicion": 5, "row": 2, "cols": 4},
            "tipo_cotizante": {"posicion": 6, "row": 2, "cols": 4},
            "tipo_salario": {"posicion": 7, "row": 3, "cols": 4},
            "salario_basico": {"posicion": 8, "row": 3, "cols": 4},
            "posee_salario_minimo": {"posicion": 9, "row": 3, "cols": 4},
            "forma_pago": {"posicion": 10, "row": 4, "cols": 4},
            "banco": {"posicion": 11, "row": 4, "cols": 4},
            "tipo_cuenta": {"posicion": 12, "row": 4, "cols": 2},
            "cuenta_bancaria": {"posicion": 13, "row": 4, "cols": 2},
            "entidad_eps": {"posicion": 14, "row": 5, "cols": 3},
            "entidad_afp": {"posicion": 15, "row": 5, "cols": 3},
            "entidad_cesantia": {"posicion": 16, "row": 5, "cols": 3},
            "entidad_ccf": {"posicion": 17, "row": 5, "cols": 3},
            "entidad_arl": {"posicion": 21, "row": 6, "cols": 4},
            "riesgo_arl": {"posicion": 18, "row": 6, "cols": 4},
            "cargo": {"posicion": 19, "row": 6, "cols": 4},
            "estado_contrato": {"posicion": 20, "row": 6, "cols": 4},
        }
