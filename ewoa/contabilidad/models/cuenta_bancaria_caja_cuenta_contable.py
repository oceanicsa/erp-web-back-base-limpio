"""Cuenta PUC asociada a una cuenta bancaria/caja de CxC."""

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


@auditlog.register()
class CuentaBancariaCajaCuentaContable(CreateUpdateMixin):
    """
    Cuenta contable de tesorería para una ``CuentaBancariaCaja`` (recibos CxC).

    Tabla: ttp_cuenta_bancaria_caja_cuenta_contable (BD empresa).
    """

    cuenta_bancaria_caja = models.OneToOneField(
        "cxc.CuentaBancariaCaja",
        on_delete=models.CASCADE,
        related_name="cuenta_contable_param",
        verbose_name=_("cuenta bancaria / caja"),
    )
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="cuentas_bancarias_caja",
        verbose_name=_("cuenta contable"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_cuenta_bancaria_caja_cuenta_contable"
        verbose_name = _("cuenta bancaria caja cuenta contable")
        verbose_name_plural = _("cuentas bancarias caja cuentas contables")
        ordering = ["cuenta_bancaria_caja_id"]
        permissions = [
            (
                "cuentabancariacajacuentacontable_export",
                _("Exportar cuentas bancarias caja contables"),
            ),
            (
                "cuentabancariacajacuentacontable_print",
                _("Imprimir cuentas bancarias caja contables"),
            ),
        ]

    def __str__(self) -> str:
        return f"Caja {self.cuenta_bancaria_caja_id} " f"→ {self.cuenta_contable_id}"

    @property
    def cuenta_bancaria_caja_desc(self) -> str:
        return str(self.cuenta_bancaria_caja)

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
                llave="cuenta_bancaria_caja_desc",
                titulo="Cuenta bancaria / caja",
                ancho_porcentaje=30,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_cuenta",
                titulo="Cuenta contable",
                ancho_porcentaje=14,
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
                llave="cuenta_bancaria_caja_id",
                titulo="Id cuenta bancaria / caja",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_cuenta",
                titulo="Cuenta contable",
                tipo=str,
            ),
        ]
