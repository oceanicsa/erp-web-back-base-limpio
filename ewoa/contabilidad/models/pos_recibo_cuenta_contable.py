"""Parametrización cuenta contrapartida por tipo de recibo POS."""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class TipoReciboPosCuentaContableChoices(models.IntegerChoices):
    INGRESO = 1, _("Ingreso")
    EGRESO = 2, _("Egreso")


@auditlog.register()
class PosReciboCuentaContable(CreateUpdateMixin):
    """
    Cuenta PUC de contrapartida para recibos de ingreso/egreso POS.

    La cuenta de caja/banco se resuelve vía ``FormaPagoCuentaContable`` (clase FV).
    Tabla: ``ttp_pos_recibo_cuenta_contable``.
    """

    tipo_recibo = models.SmallIntegerField(
        _("tipo de recibo"),
        choices=TipoReciboPosCuentaContableChoices.choices,
    )
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="pos_recibos_cuenta",
        verbose_name=_("cuenta contable"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_pos_recibo_cuenta_contable"
        verbose_name = _("POS recibo cuenta contable")
        verbose_name_plural = _("POS recibos cuentas contables")
        ordering = ["tipo_recibo"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo_recibo"],
                name="uq_ttp_pos_recibo_cuenta_tipo",
            ),
        ]

    def __str__(self) -> str:
        return f"POS {self.get_tipo_recibo_display()} → {self.cuenta_contable_id}"

    @property
    def tipo_recibo_desc(self) -> str:
        return self.get_tipo_recibo_display()

    @property
    def cuenta_contable_cuenta(self) -> str:
        return getattr(self.cuenta_contable, "cuenta_contable", "")

    @property
    def cuenta_contable_desc(self) -> str:
        return getattr(self.cuenta_contable, "descripcion", "")

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="tipo_recibo_desc",
                titulo="Tipo recibo",
                ancho_porcentaje=15,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_cuenta",
                titulo="Cuenta contable",
                ancho_porcentaje=15,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_desc",
                titulo="Descripción cuenta",
                ancho_porcentaje=30,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_recibo",
                titulo="Tipo recibo (1=ingreso, 2=egreso)",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_cuenta",
                titulo="Cuenta contable",
                tipo=str,
            ),
        ]
