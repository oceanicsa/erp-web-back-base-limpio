from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.nomina.models.catalogos import TimestampedModel

PLANTILLA_CERTIFICADO = (
    "Que <Nombre> identificado(a) con cédula de ciudadanía número "
    "<Cedula>, se encuentra vinculado(a) a la empresa, desde el día "
    "<InicioContrato>, desempeñando el cargo de <Cargo>, devengando "
    "por este concepto una asignación básica mensual de $ <Sueldo>, "
    "en <TipoContrato>.\n"
    "La presente certificación se expide a solicitud de la parte "
    "interesada para trámite personal.\n"
    "Se firma en Pereira, a los <FechaExpedicion>."
)


@auditlog.register()
class NominaEmpresaConfig(TimestampedModel):
    """Configuración de nómina por empresa (un registro)."""

    exoneracion_114_1 = models.BooleanField(
        _("exoneración art. 114-1"),
        default=False,
    )
    formato_bancolombia = models.CharField(
        _("formato Bancolombia"),
        max_length=8,
        blank=True,
        default="",
    )
    cuenta_pagadora = models.CharField(
        _("cuenta pagadora"),
        max_length=20,
        blank=True,
        default="",
    )
    tipo_cuenta_pagadora = models.CharField(
        _("tipo de cuenta pagadora"),
        max_length=4,
        blank=True,
        default="",
    )
    quincena_intereses_cesantias = models.PositiveSmallIntegerField(
        _("quincena de intereses de cesantías"),
        default=1,
    )
    plantilla_certificado = models.TextField(
        _("plantilla del certificado laboral"),
        blank=True,
        default="",
    )
    entidad_arl_defecto = models.ForeignKey(
        "nomina.EntidadNomina",
        on_delete=models.PROTECT,
        verbose_name=_("ARL por defecto"),
        related_name="configs_arl_defecto",
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        verbose_name = _("configuración de nómina")
        verbose_name_plural = _("configuración de nómina")
        db_table = "nop_config_empresa"

    def __str__(self) -> str:
        return "Configuración de nómina"

    @classmethod
    def obtener(cls) -> "NominaEmpresaConfig":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    class MetaForm:
        fields = {
            "exoneracion_114_1": {"posicion": 1, "row": 1, "cols": 4},
            "formato_bancolombia": {
                "posicion": 2,
                "row": 1,
                "cols": 4,
                "help_text": "pab1, pab2, pab3, sap o vacío",
            },
            "cuenta_pagadora": {"posicion": 3, "row": 1, "cols": 4},
            "tipo_cuenta_pagadora": {"posicion": 4, "row": 2, "cols": 4},
            "entidad_arl_defecto": {"posicion": 5, "row": 2, "cols": 4},
            "quincena_intereses_cesantias": {
                "posicion": 6,
                "row": 2,
                "cols": 4,
            },
            "plantilla_certificado": {"posicion": 7, "row": 3, "cols": 12},
        }
