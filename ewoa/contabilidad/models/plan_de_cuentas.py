"""Plan de cuentas contable (PUC) por empresa."""

from typing import List

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class TipoCuentaChoices(models.TextChoices):
    MAYOR = "M", _("Mayor")
    DETALLE = "D", _("Detalle")


class NaturalezaChoices(models.TextChoices):
    DEBITO = "D", _("Débito")
    CREDITO = "C", _("Crédito")


@auditlog.register()
class PlanDeCuentas(CreateUpdateMixin):
    """
    Cuenta del plan contable (jerarquía vía cuenta_padre).

    Tabla: ctp_plan_de_cuentas (BD empresa).
    """

    cuenta_contable = models.CharField(
        _("cuenta contable"),
        max_length=30,
        unique=True,
        db_index=True,
    )
    descripcion = models.CharField(
        _("descripción"),
        max_length=250,
    )
    tipo_cuenta = models.CharField(
        _("tipo de cuenta"),
        max_length=1,
        choices=TipoCuentaChoices.choices,
    )
    naturaleza = models.CharField(
        _("naturaleza"),
        max_length=1,
        choices=NaturalezaChoices.choices,
    )
    requiere_nit = models.BooleanField(
        _("requiere NIT"),
        default=False,
    )
    requiere_centro_costo = models.BooleanField(
        _("requiere centro de costo"),
        default=False,
    )
    cuenta_padre = models.ForeignKey(
        "self",
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="cuentas_hijas",
        verbose_name=_("cuenta padre"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_plan_de_cuentas"
        verbose_name = _("plan de cuentas")
        verbose_name_plural = _("plan de cuentas")
        ordering = ["cuenta_contable"]
        permissions = [
            (
                "view_indicadorescontables",
                _("Ver indicadores contables"),
            ),
        ]

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def es_tipo_detalle(self) -> bool:
        return self.tipo_cuenta == TipoCuentaChoices.DETALLE

    @property
    def es_tipo_mayor(self) -> bool:
        return self.tipo_cuenta == TipoCuentaChoices.MAYOR

    @property
    def es_naturaleza_debito(self) -> bool:
        return self.naturaleza == NaturalezaChoices.DEBITO

    @property
    def es_naturaleza_credito(self) -> bool:
        return self.naturaleza == NaturalezaChoices.CREDITO

    def clean(self) -> None:
        super().clean()
        if (
            self.tipo_cuenta == TipoCuentaChoices.DETALLE
            and self.pk
            and self.cuentas_hijas.exists()
        ):
            raise ValidationError(
                {
                    "tipo_cuenta": _(
                        "No se puede tener una cuenta de tipo Detalle si tiene subcuentas."
                    )
                }
            )

    def __str__(self) -> str:
        return f"{self.cuenta_contable} - {self.descripcion}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="cuenta_contable",
                titulo="Cuenta contable",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="tipo_cuenta",
                titulo="Tipo cuenta",
                ancho_porcentaje=9,
            ),
            ExportarColumnaProp(
                llave="naturaleza",
                titulo="Naturaleza",
                ancho_porcentaje=9,
            ),
            ExportarColumnaProp(
                llave="requiere_nit",
                titulo="Requiere NIT",
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="requiere_centro_costo",
                titulo="Requiere centro de costo",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cuenta_padre.cuenta_contable",
                titulo="Cuenta padre",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=6),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        tipo_opciones = [(c.value, str(c.label)) for c in TipoCuentaChoices]
        naturaleza_opciones = [(c.value, str(c.label)) for c in NaturalezaChoices]
        return [
            CampoDescripcionTipoImportar(
                llave="cuenta_contable",
                titulo="Cuenta contable",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="descripcion",
                titulo="Descripción",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="tipo_cuenta",
                titulo="Tipo cuenta",
                tipo=str,
                opciones=tipo_opciones,
            ),
            CampoDescripcionTipoImportar(
                llave="naturaleza",
                titulo="Naturaleza",
                tipo=str,
                opciones=naturaleza_opciones,
            ),
            CampoDescripcionTipoImportar(
                llave="requiere_nit",
                titulo="Requiere NIT",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="requiere_centro_costo",
                titulo="Requiere centro de costo",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_padre_contable",
                titulo="Cuenta padre",
                tipo=str,
            ),
        ]
