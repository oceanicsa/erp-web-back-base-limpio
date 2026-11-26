"""Parametrización contable de retenciones por grupo de producto y clase documento."""

from __future__ import annotations

from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.constants.herencia_clase_documento_contable import (
    CLASE_BASE_CUENTA_CONTABILIDAD,
    CLASES_NOTA_CREDITO_CONTABILIDAD,
    CLASES_PARAMETRIZABLES_CONTABILIDAD,
    clase_documento_cuenta_base,
    es_nota_credito_contabilidad,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.utils.naturaleza_contable import naturaleza_opuesta
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    ModeloImportableExportable,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

CLASES_DOCUMENTO_INVENTARIO_VALIDAS = frozenset(
    TipoDocumentoConstants.get_clase_naturaleza_rules().keys()
)

# Solo estas se parametrizan en UI/API (NC/ND y DS heredan cuenta de FV/FC).
CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO = CLASES_PARAMETRIZABLES_CONTABILIDAD

# Clases que el motor puede asentar con retención (incluye notas y DS).
CLASES_DOCUMENTO_RETENCION_MOTOR = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
    }
)

_CLASE_BASE_CUENTA_RETENCION = CLASE_BASE_CUENTA_CONTABILIDAD
CLASES_NOTA_CREDITO_RETENCION = CLASES_NOTA_CREDITO_CONTABILIDAD

TEXTO_REGLA_NOTAS_RETENCION = (
    "Nota Crédito: invierte la naturaleza contable (Débito↔Crédito) de la "
    "retención del documento base (Factura Venta o Factura Compra), conservando "
    "la misma cuenta contable. Nota Débito: repite la misma naturaleza y la "
    "misma cuenta del documento base. Documento Soporte y su Nota de Ajuste "
    "heredan las cuentas de Factura Compra (la nota de ajuste invierte). "
    "No se parametriza una cuenta aparte para notas ni DS: se hereda de FV/FC."
)


def clase_documento_cuenta_retencion(clase_documento: int) -> int:
    """
    Clase cuya parametrización PUC de retención se usa.

    NC/ND heredan FV/FC; Doc. Soporte reutiliza cuentas de FC.
    """
    return clase_documento_cuenta_base(clase_documento)


def naturaleza_retencion_por_clase(clase_documento: int) -> str:
    """
    Naturaleza del asiento de retención (RF/RI).

    Base: FV → Débito; FC/DS → Crédito.
    NC = contra-movimiento del base; ND = mismo sentido del base.
    """
    clase = int(clase_documento)
    clase_base = clase_documento_cuenta_retencion(clase)
    if clase_base == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        naturaleza_base = DebitoCreditoChoices.DEBITO
    elif clase_base == TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
        naturaleza_base = DebitoCreditoChoices.CREDITO
    else:
        raise ValueError(
            f"Clase de documento sin naturaleza de retención: {clase_documento}"
        )
    if es_nota_credito_contabilidad(clase):
        return naturaleza_opuesta(naturaleza_base)
    return naturaleza_base


CLASE_DOCUMENTO_RETENCION_CHOICES = (
    (TipoDocumentoConstants.CLASE_FACTURA_VENTA, _("Factura venta")),
    (TipoDocumentoConstants.CLASE_FACTURA_COMPRA, _("Factura compra")),
)

CUENTAS_API = (
    "cuenta_retefuente_declarante",
    "cuenta_retefuente_no_declarante",
    "cuenta_reteica_declarante",
    "cuenta_reteica_no_declarante",
)


@auditlog.register()
class TipoInventarioRetencionCuentaContable(ModeloImportableExportable):
    """
    Cuentas PUC de retenciones por grupo de producto y clase de documento.

    Tabla: inp_tipo_inventario_retencion_cuenta_contable (BD empresa).
    """

    grupo = models.ForeignKey(
        "inventory.Grupo",
        on_delete=models.CASCADE,
        related_name="retenciones_cuentas_contables",
        verbose_name=_("grupo de producto"),
    )
    concepto_retencion = models.ForeignKey(
        "contabilidad.ConceptoRetencion",
        on_delete=models.PROTECT,
        related_name="parametrizaciones_grupo_producto",
        verbose_name=_("concepto de retención"),
        null=True,
        blank=True,
        help_text=_(
            "Catálogo admin (réplica). Las tarifas % se leen del concepto; "
            "no son editables en esta parametrización."
        ),
    )
    clase_documento = models.SmallIntegerField(
        _("clase de documento"),
        choices=CLASE_DOCUMENTO_RETENCION_CHOICES,
        db_index=True,
    )
    cuenta_retefuente_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="ti_ret_rf_decl",
        verbose_name=_("cuenta retefuente declarante"),
        null=True,
        blank=True,
    )
    cuenta_retefuente_no_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="ti_ret_rf_no_decl",
        verbose_name=_("cuenta retefuente no declarante"),
        null=True,
        blank=True,
    )
    cuenta_reteica_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="ti_ret_ri_decl",
        verbose_name=_("cuenta reteica declarante"),
        null=True,
        blank=True,
    )
    cuenta_reteica_no_declarante = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="ti_ret_ri_no_decl",
        verbose_name=_("cuenta reteica no declarante"),
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "inp_tipo_inventario_retencion_cuenta_contable"
        verbose_name = _("grupo producto retención cuenta contable")
        verbose_name_plural = _("Grupos de producto - Retenciones")
        ordering = ["grupo_id", "clase_documento"]
        constraints = [
            models.UniqueConstraint(
                fields=["grupo", "clase_documento"],
                name="uq_inp_ti_ret_cuenta_grupo_clase",
            ),
            models.CheckConstraint(
                check=Q(
                    clase_documento__in=sorted(
                        CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO
                    )
                ),
                name="chk_inp_ti_ret_clase_documento",
            ),
        ]
        permissions = [
            (
                "tipoinventarioretencioncuentacontable_export",
                _("Exportar tipos inventario retenciones cuentas"),
            ),
            (
                "tipoinventarioretencioncuentacontable_print",
                _("Imprimir tipos inventario retenciones cuentas"),
            ),
        ]

    def __str__(self) -> str:
        return f"Grupo ret {self.grupo_id} / clase {self.clase_documento}"

    @property
    def grupo_desc(self) -> str:
        return getattr(self.grupo, "descripcion", "")

    @property
    def clase_documento_desc(self) -> str:
        return TipoDocumentoConstants.get_clase_documento_display(self.clase_documento)

    @property
    def concepto_retencion_desc(self) -> str:
        return getattr(self.concepto_retencion, "concepto", "") or ""

    def _cuenta_id(self, attr: str) -> int | None:
        cuenta = getattr(self, attr, None)
        return cuenta.pk if cuenta else None

    def _cuenta_campo(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "cuenta_contable", "") if cuenta else ""

    def _cuenta_desc(self, attr: str) -> str:
        cuenta = getattr(self, attr, None)
        return getattr(cuenta, "descripcion", "") if cuenta else ""

    @property
    def cuenta_retefuente_declarante_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_retefuente_declarante")

    @property
    def cuenta_retefuente_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_retefuente_declarante")

    @property
    def cuenta_retefuente_no_declarante_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_retefuente_no_declarante")

    @property
    def cuenta_retefuente_no_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_retefuente_no_declarante")

    @property
    def cuenta_reteica_declarante_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_reteica_declarante")

    @property
    def cuenta_reteica_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_reteica_declarante")

    @property
    def cuenta_reteica_no_declarante_cuenta(self) -> str:
        return self._cuenta_campo("cuenta_reteica_no_declarante")

    @property
    def cuenta_reteica_no_declarante_desc(self) -> str:
        return self._cuenta_desc("cuenta_reteica_no_declarante")

    def serializar_grupo_producto_api(self) -> dict:
        """Única fuente de verdad de la fila grupo en la API de lectura."""
        concepto = self.concepto_retencion
        resultado: dict = {
            "grupo_producto": self.grupo_id,
            "grupo_producto_desc": self.grupo_desc,
            "concepto_retencion": concepto.pk if concepto else None,
            "concepto_retencion_desc": self.concepto_retencion_desc,
            "concepto_retencion_anio": getattr(concepto, "anio", None),
            "pct_declarante": (str(concepto.pct_declarante) if concepto else None),
            "pct_no_declarante": (
                str(concepto.pct_no_declarante) if concepto else None
            ),
            "valor_base_uvt": (str(concepto.valor_base_uvt) if concepto else None),
        }
        for api_key in CUENTAS_API:
            resultado[api_key] = self._cuenta_id(api_key)
            resultado[f"{api_key}_cod"] = self._cuenta_campo(api_key)
            resultado[f"{api_key}_desc"] = self._cuenta_desc(api_key)
        return resultado

    @classmethod
    def serializar_grupo(
        cls,
        clase_documento: int,
        registros: list["TipoInventarioRetencionCuentaContable"],
    ) -> dict:
        ordenados = sorted(registros, key=lambda r: r.grupo_desc.lower())
        created_at = min((r.created_at for r in registros), default=None)
        updated_at = max((r.updated_at for r in registros), default=None)
        return {
            "id": clase_documento,
            "clase_documento": clase_documento,
            "clase_documento_desc": TipoDocumentoConstants.get_clase_documento_display(
                clase_documento
            ),
            "grupos_producto": [r.serializar_grupo_producto_api() for r in ordenados],
            "created_at": created_at,
            "updated_at": updated_at,
        }

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="grupo_desc",
                titulo="Grupo de producto",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="concepto_retencion_desc",
                titulo="Concepto retención",
                ancho_porcentaje=16,
            ),
            ExportarColumnaProp(
                llave="clase_documento_desc",
                titulo="Clase documento",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cuenta_retefuente_declarante_cuenta",
                titulo="RF declarante",
                ancho_porcentaje=11,
            ),
            ExportarColumnaProp(
                llave="cuenta_retefuente_no_declarante_cuenta",
                titulo="RF no declarante",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="cuenta_reteica_declarante_cuenta",
                titulo="RI declarante",
                ancho_porcentaje=11,
            ),
            ExportarColumnaProp(
                llave="cuenta_reteica_no_declarante_cuenta",
                titulo="RI no declarante",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=12,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="grupo_descripcion",
                titulo="Grupo de producto",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="clase_documento",
                titulo="Clase documento",
                tipo=int,
            ),
        ]
