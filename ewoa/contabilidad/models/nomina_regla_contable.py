"""
Parametrización contable: concepto de nómina × centro de costo.
"""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.constants.nomina_contabilidad import (
    BLOQUE_CHOICES,
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
)
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class NominaReglaContable(CreateUpdateMixin):
    """
    Regla: bloque + CC + concepto → cuenta, naturaleza y tercero.
    """

    centro_costo = models.ForeignKey(
        "common.CentroDeCosto",
        on_delete=models.PROTECT,
        related_name="nomina_reglas_contables",
        verbose_name=_("centro de costo"),
    )
    bloque = models.CharField(
        _("bloque documento"),
        max_length=3,
        choices=BLOQUE_CHOICES,
        db_index=True,
    )
    codigo_concepto = models.CharField(
        _("código concepto"),
        max_length=40,
        db_index=True,
    )
    nomina_concepto = models.ForeignKey(
        "nomina.NominaConcepto",
        on_delete=models.PROTECT,
        related_name="reglas_contables",
        verbose_name=_("concepto de nómina"),
        null=True,
        blank=True,
    )
    tipo_regla = models.CharField(_("tipo de regla"), max_length=20, db_index=True)
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="nomina_reglas",
        verbose_name=_("cuenta contable"),
        null=True,
        blank=True,
    )
    naturaleza = models.CharField(
        _("naturaleza"),
        max_length=1,
        choices=(("D", _("Débito")), ("C", _("Crédito"))),
        blank=True,
        default="",
    )
    tercero_modo = models.CharField(_("tercero"), max_length=20, blank=True, default="")
    activo = models.BooleanField(_("activo"), default=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctb_nomina_regla_contable"
        verbose_name = _("regla contable de nómina")
        verbose_name_plural = _("reglas contables de nómina")
        ordering = ["centro_costo_id", "bloque", "codigo_concepto", "tipo_regla"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "centro_costo",
                    "bloque",
                    "codigo_concepto",
                    "tipo_regla",
                ],
                name="uq_ctb_nomina_regla_cc_bloque_cod_tipo",
            ),
        ]
        permissions = [
            (
                "nomina_regla_contable_export",
                _("Exportar reglas contables de nómina"),
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.bloque}/{self.codigo_concepto} CC {self.centro_costo_id} "
            f"({self.tipo_regla})"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="bloque", titulo="Bloque"),
            ExportarColumnaProp(llave="codigo_concepto", titulo="Concepto"),
            ExportarColumnaProp(llave="tipo_regla", titulo="Tipo regla"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []

    @property
    def configurado(self) -> bool:
        if self.codigo_concepto == CODIGO_CONTRAPARTIDA_DIFERENCIA:
            return self.cuenta_contable_id is not None
        return (
            self.cuenta_contable_id is not None
            and self.naturaleza in ("D", "C")
            and bool(self.tercero_modo)
        )
