from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.nomina.models.catalogos import TimestampedModel
from ewoa.users.fields import Base64Field


class SexoChoices(models.TextChoices):
    MASCULINO = "M", _("Masculino")
    FEMENINO = "F", _("Femenino")
    PREFIERE_NO_DECIR = "X", _("Prefiere no decir")
    NO_BINARIO = "NB", _("No binario")
    TRANSGENERO = "T", _("Transgénero")


class GrupoSanguineoChoices(models.TextChoices):
    A = "A", "A"
    B = "B", "B"
    AB = "AB", "AB"
    O = "O", "O"


class RhChoices(models.TextChoices):
    POSITIVO = "+", "+"
    NEGATIVO = "-", "-"


class EstadoCivilChoices(models.TextChoices):
    SOLTERO = "S", _("Soltero(a)")
    CASADO = "C", _("Casado(a)")
    UNION_LIBRE = "U", _("Unión libre")
    DIVORCIADO = "P", _("Divorciado/Separado(a)")
    VIUDO = "V", _("Viudo(a)")


class TipoRevisionSalarialChoices(models.TextChoices):
    ANUAL = "Anual", _("Anual")
    SEMESTRAL = "Semestral", _("Semestral")
    NO_APLICA = "No aplica", _("No aplica")


@auditlog.register()
class Empleado(TimestampedModel):
    identificacion = models.CharField(
        _("identificación"),
        max_length=20,
        unique=True,
        db_index=True,
    )
    nombre1 = models.CharField(_("primer nombre"), max_length=30)
    nombre2 = models.CharField(
        _("segundo nombre"), max_length=30, blank=True, default=""
    )
    apellido1 = models.CharField(_("primer apellido"), max_length=30)
    apellido2 = models.CharField(
        _("segundo apellido"), max_length=30, blank=True, default=""
    )
    nombre_completo = models.CharField(
        _("nombre completo"), max_length=120, blank=True, default=""
    )
    tipo_identificacion = models.ForeignKey(
        "common.TipoDeIdentificacion",
        on_delete=models.PROTECT,
        verbose_name=_("tipo de identificación"),
        related_name="empleados_nomina",
    )
    email = models.EmailField(_("email"), max_length=200, blank=True, default="")
    telefono = models.CharField(_("teléfono"), max_length=50, blank=True, default="")
    direccion = models.CharField(_("dirección"), max_length=150, blank=True, default="")
    ciudad_residencia = models.ForeignKey(
        "common.Ciudad",
        on_delete=models.PROTECT,
        verbose_name=_("ciudad de residencia"),
        related_name="empleados_residencia",
        null=True,
        blank=True,
    )
    ciudad_nacimiento = models.ForeignKey(
        "common.Ciudad",
        on_delete=models.PROTECT,
        verbose_name=_("ciudad de nacimiento"),
        related_name="empleados_nacimiento",
        null=True,
        blank=True,
    )
    ciudad_expedicion_documento = models.ForeignKey(
        "common.Ciudad",
        on_delete=models.PROTECT,
        verbose_name=_("ciudad de expedición del documento"),
        related_name="empleados_expedicion_documento",
        null=True,
        blank=True,
    )
    fecha_nacimiento = models.DateField(_("fecha de nacimiento"), null=True, blank=True)
    fecha_expedicion_documento = models.DateField(
        _("fecha de expedición del documento"), null=True, blank=True
    )
    sexo = models.CharField(
        _("sexo"),
        max_length=2,
        choices=SexoChoices.choices,
        blank=True,
        default="",
    )
    grupo_sanguineo = models.CharField(
        _("grupo sanguíneo"),
        max_length=2,
        choices=GrupoSanguineoChoices.choices,
        blank=True,
        default="",
    )
    rh = models.CharField(
        _("RH"),
        max_length=1,
        choices=RhChoices.choices,
        blank=True,
        default="",
    )
    estado_civil = models.CharField(
        _("estado civil"),
        max_length=1,
        choices=EstadoCivilChoices.choices,
        blank=True,
        default="",
    )
    observaciones = models.TextField(_("observaciones"), blank=True, default="")
    foto = Base64Field(_("foto"), blank=True, null=True, default=None)
    activo = models.BooleanField(_("activo"), default=True)
    tipo_revision_salarial = models.CharField(
        _("tipo de revisión salarial"),
        max_length=20,
        choices=TipoRevisionSalarialChoices.choices,
        blank=True,
        default="",
    )
    fecha_revision_cesantias = models.DateField(
        _("fecha de revisión de cesantías"), null=True, blank=True
    )
    tercero = models.ForeignKey(
        "common.Tercero",
        on_delete=models.SET_NULL,
        verbose_name=_("tercero"),
        related_name="empleados_nomina",
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("empleado")
        verbose_name_plural = _("empleados")
        ordering = ["apellido1", "nombre1"]
        db_table = "nop_empleado"

    def __str__(self):
        nombre = (self.nombre_completo or "").strip()
        identificacion = str(self.identificacion or "").strip()
        if nombre and identificacion:
            return f"{nombre} - {identificacion}"
        return nombre or identificacion

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="identificacion",
                titulo="Identificación",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="tipo_identificacion.descripcion",
                titulo="Tipo identificación",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="nombre_completo",
                titulo="Nombre completo",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(llave="email", titulo="Email", ancho_porcentaje=16),
            ExportarColumnaProp(
                llave="telefono", titulo="Teléfono", ancho_porcentaje=10
            ),
            ExportarColumnaProp(
                llave="fecha_nacimiento",
                titulo="Fecha nacimiento",
                ancho_porcentaje=12,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="ciudad_residencia.descripcion",
                titulo="Ciudad residencia",
                ancho_porcentaje=14,
            ),
        ]

    class MetaForm:
        fields = {
            "tipo_identificacion": {"posicion": 1, "row": 1, "cols": 4},
            "identificacion": {"posicion": 2, "row": 1, "cols": 4},
            "apellido1": {"posicion": 3, "row": 2, "cols": 3},
            "apellido2": {"posicion": 4, "row": 2, "cols": 3},
            "nombre1": {"posicion": 5, "row": 2, "cols": 3},
            "nombre2": {"posicion": 6, "row": 2, "cols": 3},
            "email": {"posicion": 7, "row": 3, "cols": 4},
            "telefono": {"posicion": 8, "row": 3, "cols": 4},
            "fecha_nacimiento": {"posicion": 9, "row": 3, "cols": 4},
            "direccion": {"posicion": 10, "row": 4, "cols": 6},
            "ciudad_residencia": {"posicion": 11, "row": 4, "cols": 6},
            "sexo": {"posicion": 12, "row": 5, "cols": 3},
            "estado_civil": {"posicion": 13, "row": 5, "cols": 3},
            "grupo_sanguineo": {"posicion": 14, "row": 5, "cols": 3},
            "rh": {"posicion": 15, "row": 5, "cols": 3},
            "observaciones": {"posicion": 16, "row": 6, "cols": 12},
        }
