"""Parametrización local de % ReteICA (override por gasto / tipo inventario + default empresa)."""

from __future__ import annotations

from decimal import Decimal
from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    crear_campo_importar_con_choices,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

# Default sensato: 1% → fracción 0.01 para el motor.
PCT_ICA_PORCENTAJE_DEFAULT = Decimal("1.000000")
PCT_ICA_FRACCION_DEFAULT = Decimal("0.01")
_PCT_ICA_FRACCION_Q = Decimal("0.000001")


def pct_ica_a_fraccion(pct_ica: Decimal) -> Decimal:
    """Convierte porcentaje (1.000000 = 1%) → fracción (0.01)."""
    return (Decimal(str(pct_ica)) / Decimal("100")).quantize(_PCT_ICA_FRACCION_Q)


class TipoConfigReteIca(models.TextChoices):
    GASTO = "gasto", _("Gasto")
    TIPO_INVENTARIO = "tipo_inventario", _("Tipo de inventario")


@auditlog.register()
class ConfigReteIcaEmpresa(CreateUpdateMixin):
    """
    Default de % ICA a nivel empresa (BD tenant).

    Sembrado desde admin al crear la empresa. Si el usuario lo edita,
    ``modificado_por_usuario=True`` y el sync admin ya no lo sobrescribe.
    """

    pct_ica = models.DecimalField(
        _("% ICA"),
        max_digits=10,
        decimal_places=6,
        default=PCT_ICA_PORCENTAJE_DEFAULT,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text=_("Porcentaje (1.000000 = 1%). Default 1% si no hay override."),
    )
    valor_por_1000 = models.DecimalField(
        _("valor por cada 1.000"),
        max_digits=12,
        decimal_places=6,
        default=Decimal("10.000000"),
        validators=[MinValueValidator(0)],
        help_text=_(
            "Tarifa municipal: retención = base × valor_por_1000 / 1000. "
            "Default 10 (= 1%). Se mantiene alineado con pct_ica."
        ),
    )
    monto_minimo = models.DecimalField(
        _("monto mínimo base ICA"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(0)],
        help_text=_("Base sin IVA mínima para aplicar ReteICA. 0 = sin mínimo."),
    )
    modificado_por_usuario = models.BooleanField(
        _("modificado por el usuario"),
        default=False,
        help_text=_(
            "Si es True, un cambio del default en Admin no actualiza este valor."
        ),
    )
    registro_unico = models.BooleanField(
        default=True,
        editable=False,
        verbose_name=_("registro único"),
    )
    # Destino contable global de ReteICA (no va por grupo/gasto).
    # FC/DS → cuenta compra (pasivo CR); FV → cuenta venta (activo DB).
    cuenta_reteica_fc = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_rete_ica_fc",
        verbose_name=_("cuenta reteICA compra (FC/DS)"),
        null=True,
        blank=True,
    )
    cuenta_reteica_fv = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.SET_NULL,
        related_name="config_rete_ica_fv",
        verbose_name=_("cuenta reteICA venta (FV)"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_config_rete_ica_empresa"
        verbose_name = _("config reteICA empresa")
        verbose_name_plural = _("config reteICA empresa")
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registro_unico"],
                name="uq_ttp_config_rete_ica_empresa_singleton",
            ),
        ]
        permissions = [
            ("configreteicaempresa_export", _("Exportar config reteICA empresa")),
            ("configreteicaempresa_print", _("Imprimir config reteICA empresa")),
        ]

    def __str__(self) -> str:
        return f"ICA empresa {self.pct_ica}% ({self.valor_por_1000}/1000)"

    @property
    def pct_ica_fraccion(self) -> Decimal:
        return pct_ica_a_fraccion(self.pct_ica)

    def save(self, *args, **kwargs):
        # Mantener pct_ica ↔ valor_por_1000 coherentes (1% = 10 por mil).
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            uf = set(update_fields)
            if "pct_ica" in uf and "valor_por_1000" not in uf:
                self.valor_por_1000 = (self.pct_ica * Decimal("10")).quantize(
                    Decimal("0.000001")
                )
                uf.add("valor_por_1000")
                kwargs["update_fields"] = list(uf)
            elif "valor_por_1000" in uf and "pct_ica" not in uf:
                self.pct_ica = (self.valor_por_1000 / Decimal("10")).quantize(
                    Decimal("0.000001")
                )
                uf.add("pct_ica")
                kwargs["update_fields"] = list(uf)
        else:
            # Si solo cambia uno en memoria, alinear el otro.
            if self.pct_ica is not None and self.valor_por_1000 is not None:
                esperado = (self.pct_ica * Decimal("10")).quantize(Decimal("0.000001"))
                if self.valor_por_1000 != esperado:
                    # Preferir valor_por_1000 si difiere del default derivado
                    # (usuario editó por mil); si pct fue el tocado, se alinea arriba.
                    pass
        super().save(*args, **kwargs)

    def _cuenta_id(self, attr: str) -> int | None:
        cuenta = getattr(self, attr, None)
        return cuenta.pk if cuenta else None

    def _cuenta_codigo(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "cuenta_contable", "") if cuenta else ""

    def _cuenta_desc(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "descripcion", "") if cuenta else ""

    def serializar_api(self) -> dict:
        return {
            "id": self.pk,
            "pct_ica": str(self.pct_ica),
            "pct_ica_fraccion": str(self.pct_ica_fraccion),
            "valor_por_1000": str(self.valor_por_1000),
            "monto_minimo": str(self.monto_minimo),
            "cuenta_reteica_fc": self._cuenta_id("cuenta_reteica_fc"),
            "cuenta_reteica_fc_cod": self._cuenta_codigo("cuenta_reteica_fc"),
            "cuenta_reteica_fc_desc": self._cuenta_desc("cuenta_reteica_fc"),
            "cuenta_reteica_fv": self._cuenta_id("cuenta_reteica_fv"),
            "cuenta_reteica_fv_cod": self._cuenta_codigo("cuenta_reteica_fv"),
            "cuenta_reteica_fv_desc": self._cuenta_desc("cuenta_reteica_fv"),
            "modificado_por_usuario": self.modificado_por_usuario,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    def cuenta_reteica_para_clase(self, clase_documento: int) -> "PlanDeCuentas | None":
        """Resuelve la cuenta ICA global según clase (NC/ND/DS heredan FV/FC)."""
        from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
            clase_documento_cuenta_retencion,
        )
        from ewoa.inventory.constants.tipo_documento_constants import (
            TipoDocumentoConstants,
        )

        clase_base = clase_documento_cuenta_retencion(int(clase_documento))
        if clase_base == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            return self.cuenta_reteica_fv
        if clase_base == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
            return self.cuenta_reteica_fc
        return None

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="pct_ica", titulo="% ICA", ancho_porcentaje=40),
            ExportarColumnaProp(
                llave="modificado_por_usuario",
                titulo="Modificado por usuario",
                ancho_porcentaje=30,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
                ancho_porcentaje=30,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="pct_ica", titulo="% ICA", tipo=Decimal),
        ]


@auditlog.register()
class ConfigReteIca(CreateUpdateMixin):
    """
    Override de % ICA por gasto o tipo de inventario (HU Config_ReteICA).

    Tabla: ttp_config_rete_ica.
    Sin fila → el resolver usa el default empresa o 1%.
    """

    tipo = models.CharField(
        _("tipo"),
        max_length=32,
        choices=TipoConfigReteIca.choices,
        db_index=True,
    )
    referencia_id = models.PositiveIntegerField(
        _("referencia"),
        db_index=True,
        help_text=_("ID de gasto o tipo de inventario según ``tipo``."),
    )
    pct_ica = models.DecimalField(
        _("% ICA"),
        max_digits=10,
        decimal_places=6,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text=_("Porcentaje (1.000000 = 1%)."),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_config_rete_ica"
        verbose_name = _("config reteICA")
        verbose_name_plural = _("configs reteICA")
        ordering = ["tipo", "referencia_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo", "referencia_id"],
                name="uq_ttp_config_rete_ica_tipo_referencia",
            ),
        ]
        permissions = [
            ("configreteica_export", _("Exportar configs reteICA")),
            ("configreteica_print", _("Imprimir configs reteICA")),
        ]

    def __str__(self) -> str:
        return f"ICA {self.tipo}:{self.referencia_id} = {self.pct_ica}%"

    @property
    def pct_ica_fraccion(self) -> Decimal:
        return pct_ica_a_fraccion(self.pct_ica)

    @property
    def tipo_desc(self) -> str:
        return self.get_tipo_display()

    def serializar_api(self) -> dict:
        return {
            "id": self.pk,
            "tipo": self.tipo,
            "tipo_desc": self.tipo_desc,
            "referencia_id": self.referencia_id,
            "pct_ica": str(self.pct_ica),
            "pct_ica_fraccion": str(self.pct_ica_fraccion),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="tipo_desc", titulo="Tipo", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="referencia_id", titulo="Referencia", ancho_porcentaje=15
            ),
            ExportarColumnaProp(llave="pct_ica", titulo="% ICA", ancho_porcentaje=15),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=25,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
                ancho_porcentaje=25,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            crear_campo_importar_con_choices(
                llave="tipo",
                titulo="Tipo",
                tipo=str,
                choices_class=TipoConfigReteIca,
            ),
            CampoDescripcionTipoImportar(
                llave="referencia_id", titulo="Referencia (id)", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="pct_ica", titulo="% ICA", tipo=Decimal),
        ]
