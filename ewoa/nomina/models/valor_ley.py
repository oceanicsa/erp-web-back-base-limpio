import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class ValorLey(models.Model):
    """Parámetros de ley colombianos para nómina (SMLV, %, recargos, etc.)."""

    class Codigo(models.TextChoices):
        SMLV = "SMLV", _("Salario mínimo legal vigente")
        PCT_SALUD_EMPLEADO = "PCT_SALUD_EMPLEADO", _("% Salud empleado")
        PCT_SALUD_EMPLEADOR = "PCT_SALUD_EMPLEADOR", _("% Salud empleador")
        PCT_PENSION_EMPLEADO = "PCT_PENSION_EMPLEADO", _("% Pensión empleado")
        PCT_PENSION_EMPLEADOR = "PCT_PENSION_EMPLEADOR", _("% Pensión empleador")
        AUXILIO_TRANSPORTE = "AUXILIO_TRANSPORTE", _("Auxilio de transporte")
        RECARGO_HE_DIURNA = "RECARGO_HE_DIURNA", _("Recargo HE diurna")
        RECARGO_HE_NOCTURNA = "RECARGO_HE_NOCTURNA", _("Recargo HE nocturna")
        RECARGO_DOMINICAL = "RECARGO_DOMINICAL", _("Recargo dominical / festivo")
        TOPE_IBC_MIN_SMMLV = "TOPE_IBC_MIN_SMMLV", _("Tope IBC mínimo (SMMLV)")
        TOPE_IBC_MAX_SMMLV = "TOPE_IBC_MAX_SMMLV", _("Tope IBC máximo (SMMLV)")
        TOPE_AUXILIO_SMMLV = "TOPE_AUXILIO_SMMLV", _("Tope auxilio transporte (SMMLV)")
        PCT_INTEGRAL_IBC = "PCT_INTEGRAL_IBC", _("% IBC salario integral")
        JORNADA_SEMANAL_HORAS = "JORNADA_SEMANAL_HORAS", _("Jornada semanal (horas)")
        PCT_SENA = "PCT_SENA", _("% SENA")
        PCT_ICBF = "PCT_ICBF", _("% ICBF")
        PCT_CCF = "PCT_CCF", _("% Caja de compensación")
        TOPE_EMBARGO_FRACCION = "TOPE_EMBARGO_FRACCION", _("Tope embargo (fracción)")
        PCT_CESANTIAS = "PCT_CESANTIAS", _("% Cesantías")
        PCT_INT_CESANTIAS = "PCT_INT_CESANTIAS", _("% Intereses de cesantías")
        PCT_PRIMA = "PCT_PRIMA", _("% Prima")
        PCT_VACACIONES = "PCT_VACACIONES", _("% Vacaciones")
        PCT_APOYO_LECTIVA = "PCT_APOYO_LECTIVA", _("% Apoyo de sostenimiento lectiva")

    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    codigo = models.CharField(
        _("código"), max_length=40, choices=Codigo.choices, db_index=True
    )
    fecha = models.DateField(_("fecha de vigencia"), db_index=True)
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        validators=[MinValueValidator(Decimal("0.000001"))],
    )
    activo = models.BooleanField(_("activo"), default=True)
    observaciones = models.CharField(
        _("observaciones"), max_length=300, blank=True, default=""
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("valor de ley")
        verbose_name_plural = _("valores de ley")
        ordering = ["-fecha", "codigo"]
        db_table = "nop_valor_ley"
        constraints = [
            models.UniqueConstraint(
                fields=["codigo", "fecha"],
                name="nop_valor_ley_codigo_fecha_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.codigo} {self.fecha} = {self.valor}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=28),
            ExportarColumnaProp(
                llave="fecha",
                titulo="Fecha",
                ancho_porcentaje=16,
                es_fecha=True,
            ),
            ExportarColumnaProp(llave="valor", titulo="Valor", ancho_porcentaje=16),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=12),
            ExportarColumnaProp(
                llave="observaciones",
                titulo="Observaciones",
                ancho_porcentaje=28,
            ),
        ]

    class MetaForm:
        fields = {
            "codigo": {
                "posicion": 1,
                "row": 1,
                "cols": 4,
                "required": True,
                "incluir_choices": True,
            },
            "fecha": {"posicion": 2, "row": 1, "cols": 4, "required": True},
            "valor": {
                "posicion": 3,
                "row": 1,
                "cols": 4,
                "required": True,
                "min": 0.000001,
            },
            "activo": {"posicion": 4, "row": 2, "cols": 4},
            "observaciones": {"posicion": 5, "row": 2, "cols": 8},
        }
