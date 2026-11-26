"""Parametrización cuenta contable por forma de pago y clase de documento INV."""

from typing import List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.contabilidad.constants.herencia_clase_documento_contable import (
    CLASES_PARAMETRIZABLES_CONTABILIDAD,
    clase_documento_cuenta_base,
    es_nota_credito_contabilidad,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.utils.naturaleza_contable import naturaleza_opuesta
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

# Clases cuya naturaleza inventarios define movimiento contable de FP.
CLASES_DOCUMENTO_INVENTARIO_VALIDAS = frozenset(
    TipoDocumentoConstants.get_clase_naturaleza_rules().keys()
)

CLASES_FORMA_PAGO_PARAMETRIZABLES = CLASES_PARAMETRIZABLES_CONTABILIDAD

TEXTO_REGLA_NOTAS_FORMA_PAGO = (
    "Nota Crédito: invierte la naturaleza contable (Débito↔Crédito) de la forma "
    "de pago del documento base (Factura Venta o Factura Compra), conservando la "
    "misma cuenta contable. Nota Débito: repite la misma naturaleza y la misma "
    "cuenta del documento base. No se solicita ni se parametriza una cuenta "
    "aparte para notas: se hereda automáticamente de FV/FC."
)


def clase_documento_cuenta_forma_pago(clase_documento: int) -> int:
    """
    Clase cuya parametrización PUC de forma de pago se usa.

    NC/ND heredan FV/FC. Documento Soporte y su Nota de Ajuste heredan FC.
    """
    return clase_documento_cuenta_base(clase_documento)


def _naturaleza_desde_inventario(clase_documento: int) -> str | None:
    """Mapea naturaleza inventarios (E/S) → movimiento FP (C/D) del documento base."""
    naturaleza_inv = TipoDocumentoConstants.get_clase_naturaleza_rules().get(
        clase_documento
    )
    if naturaleza_inv == TipoDocumentoConstants.NATURALEZA_ENTRADA:
        return DebitoCreditoChoices.CREDITO
    if naturaleza_inv == TipoDocumentoConstants.NATURALEZA_SALIDA:
        return DebitoCreditoChoices.DEBITO
    return None


def naturaleza_movimiento_por_clase(clase_documento: int) -> str | None:
    """
    Naturaleza contable del movimiento en la cuenta de forma de pago (tesorería/cartera).

    FV / salida: cobro → Débito. FC / entrada: pago → Crédito.

    Notas (HU formas de pago):
    - Nota Crédito = contra-movimiento del base (misma cuenta FV/FC, dirección invertida).
    - Nota Débito = mismo sentido del base (misma cuenta FV/FC, misma dirección).
    """
    clase = int(clase_documento)
    clase_base = clase_documento_cuenta_forma_pago(clase)
    naturaleza_base = _naturaleza_desde_inventario(clase_base)
    if naturaleza_base is None:
        return None
    if es_nota_credito_contabilidad(clase):
        return naturaleza_opuesta(naturaleza_base)
    return naturaleza_base


def naturaleza_movimiento_desc(clase_documento: int) -> str:
    codigo = naturaleza_movimiento_por_clase(clase_documento)
    if codigo == DebitoCreditoChoices.DEBITO:
        return str(_("Débito"))
    if codigo == DebitoCreditoChoices.CREDITO:
        return str(_("Crédito"))
    return ""


@auditlog.register()
class FormaPagoCuentaContable(CreateUpdateMixin):
    """
    Cuenta PUC asociada a una forma de pago para una clase de documento de inventario.

    Tabla: ttp_forma_pago_cuenta_contable (BD empresa).
    Solo se parametrizan FV / FC; NC/ND y Documento Soporte heredan la cuenta del base.
    """

    forma_pago = models.ForeignKey(
        "inventory.FormaDePago",
        on_delete=models.CASCADE,
        related_name="cuentas_contables",
        verbose_name=_("forma de pago"),
    )
    clase_documento = models.SmallIntegerField(_("clase de documento"))
    cuenta_contable = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.CASCADE,
        related_name="formas_pago_cuenta",
        verbose_name=_("cuenta contable"),
    )

    class Meta:
        app_label = "contabilidad"
        db_table = "ttp_forma_pago_cuenta_contable"
        verbose_name = _("forma de pago cuenta contable")
        verbose_name_plural = _("formas de pago cuentas contables")
        ordering = ["forma_pago_id", "clase_documento"]
        constraints = [
            models.UniqueConstraint(
                fields=["forma_pago", "clase_documento"],
                name="uq_ttp_forma_pago_cuenta_fp_clase",
            ),
        ]
        permissions = [
            ("formapagocuentacontable_export", _("Exportar formas pago cuentas")),
            ("formapagocuentacontable_print", _("Imprimir formas pago cuentas")),
        ]

    def __str__(self) -> str:
        return (
            f"FP {self.forma_pago_id} / clase {self.clase_documento} "
            f"→ {self.cuenta_contable_id}"
        )

    def clean(self) -> None:
        from django.core.exceptions import ValidationError

        if int(self.clase_documento) not in CLASES_FORMA_PAGO_PARAMETRIZABLES:
            raise ValidationError(
                {
                    "clase_documento": (
                        "Solo se parametrizan Factura Venta y Factura Compra. "
                        "NC/ND y Documento Soporte heredan la cuenta del documento base."
                    )
                }
            )

    @property
    def forma_pago_desc(self) -> str:
        return getattr(self.forma_pago, "descripcion", "")

    @property
    def clase_documento_desc(self) -> str:
        return TipoDocumentoConstants.get_clase_documento_display(self.clase_documento)

    @property
    def cuenta_contable_cuenta(self) -> str:
        return getattr(self.cuenta_contable, "cuenta_contable", "")

    @property
    def cuenta_contable_desc(self) -> str:
        return getattr(self.cuenta_contable, "descripcion", "")

    @property
    def clase_documento_naturaleza(self) -> str:
        return naturaleza_movimiento_por_clase(self.clase_documento) or ""

    @property
    def clase_documento_naturaleza_desc(self) -> str:
        return naturaleza_movimiento_desc(self.clase_documento)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="forma_pago_desc",
                titulo="Forma de pago",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="clase_documento_desc",
                titulo="Clase documento",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="clase_documento_naturaleza_desc",
                titulo="Naturaleza",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_cuenta",
                titulo="Cuenta contable",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="cuenta_contable_desc",
                titulo="Descripción cuenta",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
                ancho_porcentaje=16,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="forma_pago_descripcion", titulo="Forma de pago", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="clase_documento", titulo="Clase documento", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="cuenta_contable_cuenta", titulo="Cuenta contable", tipo=str
            ),
        ]
