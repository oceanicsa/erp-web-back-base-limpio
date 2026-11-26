import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.nomina.models.catalogos import TimestampedModel


@auditlog.register()
class NominaConcepto(TimestampedModel):
    class Tipo(models.TextChoices):
        DEVENGO = "devengo", _("Devengo")
        DEDUCCION = "deduccion", _("Deducción")
        APORTE = "aporte", _("Aporte")
        PROVISION = "provision", _("Provisión")

    class Clase(models.TextChoices):
        EMPLEADO = "empleado", _("Empleado")
        EMPLEADOR = "empleador", _("Empleador")
        PROVISION = "provision", _("Provisión")

    class TipoValor(models.TextChoices):
        AUTOMATICO = "automatico", _("Automático")
        MANUAL = "manual", _("Manual")
        FIJO = "fijo", _("Fijo")
        CANTIDAD = "cantidad", _("Cantidad")

    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    codigo = models.CharField(_("código"), max_length=40, unique=True, db_index=True)
    nombre = models.CharField(_("nombre"), max_length=120)
    descripcion = models.CharField(
        _("descripción"),
        max_length=500,
        blank=True,
        default="",
    )
    tipo = models.CharField(_("tipo"), max_length=20, choices=Tipo.choices)
    clase = models.CharField(_("clase"), max_length=20, choices=Clase.choices)
    salarial = models.BooleanField(_("salarial"), default=False)
    afecta_ibc = models.BooleanField(_("afecta IBC"), default=False)
    afecta_cesantias = models.BooleanField(_("afecta cesantías"), default=False)
    afecta_prima = models.BooleanField(_("afecta prima"), default=False)
    afecta_vacaciones = models.BooleanField(_("afecta vacaciones"), default=False)
    tipo_valor = models.CharField(
        _("tipo de valor"),
        max_length=20,
        choices=TipoValor.choices,
        default=TipoValor.AUTOMATICO,
    )
    recargo_pct = models.DecimalField(
        _("recargo %"),
        max_digits=8,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    valor_fijo = models.DecimalField(
        _("valor fijo"),
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    formula = models.TextField(_("fórmula"), blank=True, default="")
    es_sistema = models.BooleanField(_("concepto de sistema"), default=True)
    emite_d2 = models.BooleanField(_("emite en D2"), default=False)
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("concepto de nómina")
        verbose_name_plural = _("conceptos de nómina")
        ordering = ["codigo"]
        db_table = "nomina_concepto"

    def __str__(self) -> str:
        return f"{self.codigo} — {self.nombre}"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=14),
            ExportarColumnaProp(llave="nombre", titulo="Nombre", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(llave="tipo", titulo="Tipo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="tipo_valor", titulo="Tipo de valor", ancho_porcentaje=12
            ),
            ExportarColumnaProp(
                llave="es_sistema", titulo="Sistema", ancho_porcentaje=10
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=10),
        ]

    class MetaForm:
        fields = {
            "codigo": {"posicion": 1, "row": 1, "cols": 4, "required": True},
            "nombre": {"posicion": 2, "row": 1, "cols": 8, "required": True},
            "descripcion": {
                "posicion": 3,
                "row": 2,
                "cols": 12,
                "required": False,
            },
            "tipo": {
                "posicion": 4,
                "row": 3,
                "cols": 4,
                "required": True,
                "incluir_choices": True,
            },
            "clase": {
                "posicion": 5,
                "row": 3,
                "cols": 4,
                "required": True,
                "incluir_choices": True,
            },
            "tipo_valor": {
                "posicion": 6,
                "row": 3,
                "cols": 4,
                "required": True,
                "incluir_choices": True,
            },
            "salarial": {"posicion": 7, "row": 4, "cols": 3},
            "afecta_ibc": {"posicion": 8, "row": 4, "cols": 3},
            "afecta_cesantias": {"posicion": 9, "row": 4, "cols": 3},
            "afecta_prima": {"posicion": 10, "row": 4, "cols": 3},
            "afecta_vacaciones": {"posicion": 11, "row": 5, "cols": 3},
            "recargo_pct": {"posicion": 12, "row": 5, "cols": 3, "min": 0},
            "valor_fijo": {"posicion": 13, "row": 5, "cols": 3, "min": 0},
            "formula": {"posicion": 14, "row": 6, "cols": 12, "required": False},
            "activo": {"posicion": 15, "row": 7, "cols": 4},
        }
