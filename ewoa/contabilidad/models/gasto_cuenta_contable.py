"""Parametrización contable de gastos (HU-04).

- ``ttp_gasto_cuenta_contable``: cuenta gasto débito, cuenta gasto crédito e IVA.
- ``ttp_gasto_impuesto_consumo_cuenta_contable``: cuenta global INC (RN-13).
"""

from __future__ import annotations

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class EstadoConfiguracionGastoChoices(models.TextChoices):
    CONFIGURADO = "CONFIGURADO", _("Configurado")
    PENDIENTE = "PENDIENTE", _("Pendiente")


@auditlog.register()
class GastoCuentaContable(CreateUpdateMixin):
    """Cuentas PUC asociadas a un gasto del catálogo (débito base + IVA).

    Tabla: ttp_gasto_cuenta_contable (BD empresa).
    """

    gasto = models.OneToOneField(
        "inventory.Gasto",
        on_delete=models.CASCADE,
        related_name="cuenta_contable_param",
        verbose_name=_("gasto"),
    )
    cuenta_contable_gasto = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="gastos_cuenta_gasto",
        verbose_name=_("cuenta contable de gasto"),
    )
    cuenta_contable_iva = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="gastos_cuenta_iva",
        verbose_name=_("cuenta contable de IVA"),
        null=True,
        blank=True,
    )
    cuenta_contable_contrapartida = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="gastos_cuenta_contrapartida",
        verbose_name=_("cuenta contable de gasto (crédito)"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_gasto_cuenta_contable"
        verbose_name = _("gasto cuenta contable")
        verbose_name_plural = _("gastos cuentas contables")
        ordering = ["gasto_id"]
        permissions = [
            ("gastocuentacontable_export", _("Exportar gastos cuentas contables")),
            ("gastocuentacontable_print", _("Imprimir gastos cuentas contables")),
        ]

    def __str__(self) -> str:
        return f"Gasto {self.gasto_id} → {self.cuenta_contable_gasto_id}"

    @property
    def gasto_codigo(self) -> str:
        return getattr(self.gasto, "codigo", "") or ""

    @property
    def gasto_nombre(self) -> str:
        return getattr(self.gasto, "nombre", "") or ""

    @property
    def gasto_categoria_nombre(self) -> str:
        gasto = self.gasto
        if gasto is None:
            return "Sin categoría"
        return gasto.categoria_nombre

    @property
    def cuenta_contable_gasto_cuenta(self) -> str:
        return getattr(self.cuenta_contable_gasto, "cuenta_contable", "") or ""

    @property
    def cuenta_contable_gasto_desc(self) -> str:
        return getattr(self.cuenta_contable_gasto, "descripcion", "") or ""

    @property
    def cuenta_contable_iva_cuenta(self) -> str:
        if self.cuenta_contable_iva_id is None:
            return ""
        return getattr(self.cuenta_contable_iva, "cuenta_contable", "") or ""

    @property
    def cuenta_contable_iva_desc(self) -> str:
        if self.cuenta_contable_iva_id is None:
            return ""
        return getattr(self.cuenta_contable_iva, "descripcion", "") or ""

    @property
    def cuenta_contable_contrapartida_cuenta(self) -> str:
        if self.cuenta_contable_contrapartida_id is None:
            return ""
        return getattr(self.cuenta_contable_contrapartida, "cuenta_contable", "") or ""

    @property
    def cuenta_contable_contrapartida_desc(self) -> str:
        if self.cuenta_contable_contrapartida_id is None:
            return ""
        return getattr(self.cuenta_contable_contrapartida, "descripcion", "") or ""

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="gasto_codigo", titulo="Código gasto"),
            ExportarColumnaProp(llave="gasto_nombre", titulo="Gasto"),
            ExportarColumnaProp(llave="gasto_categoria_nombre", titulo="Categoría"),
            ExportarColumnaProp(
                llave="cuenta_contable_gasto_cuenta",
                titulo="Cuenta gasto",
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_gasto_desc",
                titulo="Descripción cuenta gasto",
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_iva_cuenta",
                titulo="Cuenta IVA",
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_iva_desc",
                titulo="Descripción cuenta IVA",
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_contrapartida_cuenta",
                titulo="Cuenta gasto (crédito)",
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_contrapartida_desc",
                titulo="Descripción cuenta gasto (crédito)",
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
                llave="gasto_codigo", titulo="Código gasto", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_gasto_cuenta",
                titulo="Cuenta gasto",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_iva_cuenta",
                titulo="Cuenta IVA",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_contrapartida_cuenta",
                titulo="Cuenta gasto (crédito)",
                tipo=str,
            ),
        ]


@auditlog.register()
class GastoImpuestoConsumoCuentaContable(CreateUpdateMixin):
    """Cuenta PUC global de impuesto al consumo para facturas de gastos (RN-13).

    Tabla: ttp_gasto_impuesto_consumo_cuenta_contable (máximo un registro).
    """

    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="gasto_impuesto_consumo",
        verbose_name=_("cuenta contable impuesto al consumo"),
    )
    # Siempre True; UniqueConstraint garantiza a lo sumo una fila.
    registro_unico = models.BooleanField(
        default=True,
        editable=False,
        verbose_name=_("registro único"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_gasto_impuesto_consumo_cuenta_contable"
        verbose_name = _("gasto impuesto consumo cuenta contable")
        verbose_name_plural = _("gasto impuesto consumo cuentas contables")
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registro_unico"],
                name="uq_ttp_gasto_impuesto_consumo_singleton",
            ),
        ]

    def __str__(self) -> str:
        return f"INC gastos → {self.cuenta_contable_id}"

    @property
    def cuenta_contable_cuenta(self) -> str:
        return getattr(self.cuenta_contable, "cuenta_contable", "") or ""

    @property
    def cuenta_contable_desc(self) -> str:
        return getattr(self.cuenta_contable, "descripcion", "") or ""

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="cuenta_contable_cuenta",
                titulo="Cuenta contable",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_desc",
                titulo="Descripción cuenta",
                ancho_porcentaje=40,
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
                llave="cuenta_contable_cuenta",
                titulo="Cuenta contable",
                tipo=str,
            ),
        ]


@auditlog.register()
class GastoImpuestoIcuiCuentaContable(CreateUpdateMixin):
    """
    Cuenta PUC global de ICUI en facturas de gastos (singleton).
    """

    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="gasto_impuesto_icui",
        verbose_name=_("cuenta contable ICUI"),
    )
    registro_unico = models.BooleanField(
        default=True,
        editable=False,
        verbose_name=_("registro único"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_gasto_impuesto_icui_cuenta_contable"
        verbose_name = _("gasto impuesto ICUI cuenta contable")
        verbose_name_plural = _("gasto impuesto ICUI cuentas contables")
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registro_unico"],
                name="uq_ttp_gasto_impuesto_icui_singleton",
            ),
        ]

    def __str__(self) -> str:
        return f"ICUI gastos → {self.cuenta_contable_id}"

    @property
    def cuenta_contable_cuenta(self) -> str:
        return getattr(self.cuenta_contable, "cuenta_contable", "") or ""

    @property
    def cuenta_contable_desc(self) -> str:
        return getattr(self.cuenta_contable, "descripcion", "") or ""

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return GastoImpuestoConsumoCuentaContable.obtener_columnas_exportar()

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return GastoImpuestoConsumoCuentaContable.obtener_campos_importar()


@auditlog.register()
class GastoImpuestoIbuaCuentaContable(CreateUpdateMixin):
    """
    Cuenta PUC global de IBUA en facturas de gastos (singleton).
    """

    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="gasto_impuesto_ibua",
        verbose_name=_("cuenta contable IBUA"),
    )
    registro_unico = models.BooleanField(
        default=True,
        editable=False,
        verbose_name=_("registro único"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_gasto_impuesto_ibua_cuenta_contable"
        verbose_name = _("gasto impuesto IBUA cuenta contable")
        verbose_name_plural = _("gasto impuesto IBUA cuentas contables")
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registro_unico"],
                name="uq_ttp_gasto_impuesto_ibua_singleton",
            ),
        ]

    def __str__(self) -> str:
        return f"IBUA gastos → {self.cuenta_contable_id}"

    @property
    def cuenta_contable_cuenta(self) -> str:
        return getattr(self.cuenta_contable, "cuenta_contable", "") or ""

    @property
    def cuenta_contable_desc(self) -> str:
        return getattr(self.cuenta_contable, "descripcion", "") or ""

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return GastoImpuestoConsumoCuentaContable.obtener_columnas_exportar()

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return GastoImpuestoConsumoCuentaContable.obtener_campos_importar()
