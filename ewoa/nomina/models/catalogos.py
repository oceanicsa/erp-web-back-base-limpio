import uuid

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


def _validar_nit_entidad(value: str) -> None:
    if not value:
        raise ValidationError(_("El NIT es obligatorio"))
    nit_clean = str(value).replace(" ", "").replace("-", "")
    if not nit_clean.isdigit():
        raise ValidationError(_("El NIT solo puede contener dígitos"))
    if len(nit_clean) < 5:
        raise ValidationError(_("El NIT debe tener al menos 5 dígitos"))
    if len(nit_clean) > 15:
        raise ValidationError(_("El NIT no puede exceder 15 dígitos"))
    if nit_clean != str(value):
        raise ValidationError(_("El NIT solo puede contener dígitos"))


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class DescripcionActivoCatalogo(models.Model):
    """Réplica tenant de catálogos admin (descripcion max 300, sin unique)."""

    descripcion = models.CharField(_("descripción"), max_length=300)
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        abstract = True
        ordering = ["descripcion"]

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return self.descripcion


@auditlog.register()
class TipoNomina(DescripcionActivoCatalogo, TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    numero_periodos_mes = models.PositiveSmallIntegerField(
        _("número de períodos por mes"),
        validators=[MinValueValidator(1)],
        help_text=_("1=mensual, 2=quincenal, 3=catorcenal, 4=semanal"),
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("tipo de nómina")
        verbose_name_plural = _("tipos de nómina")
        ordering = ["descripcion"]
        db_table = "nop_tipo_nomina"

    def __str__(self):
        return self.descripcion

    class MetaForm:
        fields = {
            "descripcion": {"posicion": 1, "row": 1, "cols": 6},
            "numero_periodos_mes": {"posicion": 2, "row": 1, "cols": 6},
            "activo": {"posicion": 3, "row": 2, "cols": 6},
        }


@auditlog.register()
class TipoContrato(DescripcionActivoCatalogo, TimestampedModel):
    class TipoDuracion(models.IntegerChoices):
        ND = 0, _("No definido")
        FIJO = 1, _("Fijo")
        INDEFINIDO = 2, _("Indefinido")
        OBRA = 3, _("Obra o labor")
        OCASIONAL = 4, _("Ocasional")
        APRENDIZAJE = 5, _("Aprendizaje")
        PRACTICA = 6, _("Práctica / Pasantía")

    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    tipo_duracion = models.PositiveSmallIntegerField(
        _("tipo de duración"),
        choices=TipoDuracion.choices,
        default=TipoDuracion.ND,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("tipo de contrato")
        verbose_name_plural = _("tipos de contrato")
        ordering = ["descripcion"]
        db_table = "nop_tipo_contrato"

    def __str__(self):
        return self.descripcion

    class MetaForm:
        fields = {
            "descripcion": {"posicion": 1, "row": 1, "cols": 6},
            "tipo_duracion": {"posicion": 2, "row": 1, "cols": 6},
            "activo": {"posicion": 3, "row": 2, "cols": 6},
        }


@auditlog.register()
class TipoCotizante(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    codigo = models.CharField(_("código"), max_length=2, unique=True)
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("tipo cotizante")
        verbose_name_plural = _("tipos cotizante")
        ordering = ["codigo"]
        db_table = "nop_tipo_cotizante"

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    class MetaForm:
        fields = {
            "codigo": {"posicion": 1, "row": 1, "cols": 4},
            "descripcion": {"posicion": 2, "row": 1, "cols": 6},
            "activo": {"posicion": 3, "row": 1, "cols": 2},
        }


@auditlog.register()
class SubTipoCotizante(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    codigo = models.CharField(_("código"), max_length=2, unique=True)
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("subtipo cotizante")
        verbose_name_plural = _("subtipos cotizante")
        ordering = ["codigo"]
        db_table = "nop_sub_tipo_cotizante"

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    class MetaForm:
        fields = {
            "codigo": {"posicion": 1, "row": 1, "cols": 4},
            "descripcion": {"posicion": 2, "row": 1, "cols": 6},
            "activo": {"posicion": 3, "row": 1, "cols": 2},
        }


@auditlog.register()
class EntidadNomina(DescripcionActivoCatalogo, TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    nit = models.CharField(
        _("NIT"),
        max_length=15,
        validators=[_validar_nit_entidad],
    )
    es_eps = models.BooleanField(_("es EPS"), default=False)
    es_afp = models.BooleanField(_("es AFP"), default=False)
    es_cesantias = models.BooleanField(_("es cesantías"), default=False)
    es_arl = models.BooleanField(_("es ARL"), default=False)
    es_ccf = models.BooleanField(_("es CCF"), default=False)
    codigo_pila = models.CharField(
        _("código PILA"), max_length=20, blank=True, default=""
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("entidad nómina")
        verbose_name_plural = _("entidades nómina")
        ordering = ["descripcion"]
        db_table = "nop_entidad"

    def __str__(self):
        return self.descripcion

    class MetaForm:
        fields = {
            "descripcion": {"posicion": 1, "row": 1, "cols": 6},
            "nit": {
                "posicion": 2,
                "row": 1,
                "cols": 6,
                "required": True,
                "max_length": 15,
            },
            "codigo_pila": {"posicion": 3, "row": 2, "cols": 6},
            "es_eps": {"posicion": 4, "row": 3, "cols": 2},
            "es_afp": {"posicion": 5, "row": 3, "cols": 2},
            "es_cesantias": {"posicion": 6, "row": 3, "cols": 2},
            "es_arl": {"posicion": 7, "row": 3, "cols": 2},
            "es_ccf": {"posicion": 8, "row": 3, "cols": 2},
            "activo": {"posicion": 9, "row": 4, "cols": 6},
        }


@auditlog.register()
class RiesgoArl(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    codigo = models.CharField(_("código"), max_length=20, unique=True)
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    porcentaje = models.DecimalField(
        _("porcentaje"),
        max_digits=8,
        decimal_places=4,
        validators=[MinValueValidator(0)],
    )
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("riesgo ARL")
        verbose_name_plural = _("riesgos ARL")
        ordering = ["codigo"]
        db_table = "nop_riesgo_arl"

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    class MetaForm:
        fields = {
            "codigo": {"posicion": 1, "row": 1, "cols": 4},
            "descripcion": {"posicion": 2, "row": 1, "cols": 5},
            "porcentaje": {"posicion": 3, "row": 1, "cols": 3},
            "activo": {"posicion": 4, "row": 2, "cols": 6},
        }


@auditlog.register()
class RetiroMotivo(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("motivo de retiro")
        verbose_name_plural = _("motivos de retiro")
        ordering = ["descripcion"]
        db_table = "nop_retiro_motivo"

    def __str__(self):
        return self.descripcion

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=70
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=30),
        ]

    class MetaForm:
        fields = {
            "descripcion": {"posicion": 1, "row": 1, "cols": 8},
            "activo": {"posicion": 2, "row": 1, "cols": 4},
        }


@auditlog.register()
class Cargo(DescripcionActivoCatalogo, TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("cargo")
        verbose_name_plural = _("cargos")
        ordering = ["descripcion"]
        db_table = "nop_cargo"

    def __str__(self):
        return self.descripcion

    class MetaForm:
        fields = {
            "descripcion": {"posicion": 1, "row": 1, "cols": 8},
            "activo": {"posicion": 2, "row": 1, "cols": 4},
        }


@auditlog.register()
class TipoNovedadPila(TimestampedModel):
    uuid = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, db_index=True
    )
    codigo = models.CharField(_("código"), max_length=8, unique=True)
    descripcion = models.CharField(_("descripción"), max_length=250, unique=True)
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "nomina"
        verbose_name = _("tipo de novedad PILA")
        verbose_name_plural = _("tipos de novedad PILA")
        ordering = ["codigo"]
        db_table = "nop_tipo_novedad_pila"

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    class MetaForm:
        fields = {
            "codigo": {"posicion": 1, "row": 1, "cols": 4, "max_length": 8},
            "descripcion": {"posicion": 2, "row": 1, "cols": 6},
            "activo": {"posicion": 3, "row": 2, "cols": 2},
        }
