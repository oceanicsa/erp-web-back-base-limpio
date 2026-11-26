from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class PosDocumentoComandaImpresion(CreateUpdateMixin):
    """
    Cantidades por DocumentoItem incluidas en impresiones de comanda (PDF o PrintNode).
    """

    documento = models.OneToOneField(
        to="inventory.Documento",
        on_delete=models.CASCADE,
        related_name="comanda_impresion_estado",
        verbose_name=_("documento"),
    )
    ultimo_lote_cantidades = models.JSONField(
        _("cantidades último lote impreso"),
        default=dict,
        blank=True,
        help_text=_(
            "Mapa item_id → cantidad incluida en la última impresión de comanda."
        ),
    )
    historico_cantidades_impresas = models.JSONField(
        _("cantidades acumuladas impresas"),
        default=dict,
        blank=True,
        help_text=_("Mapa item_id → cantidad total ya enviada a cocina por impresión."),
    )

    class Meta:
        app_label = "pos"
        verbose_name = _("estado impresión comanda")
        verbose_name_plural = _("estados impresión comanda")
        db_table = "pos_documento_comanda_impresion"

    def __str__(self) -> str:
        return f"Comanda impresión doc {self.documento_id}"

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="documento_id",
                titulo="Documento",
                ancho_porcentaje=20,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return []
