"""Relación de trazabilidad entre ítems al generar documentos a partir de otros.

Tabla: ``inm_documento_item_relacion``.
"""

from __future__ import annotations

from typing import List

from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.documentos import DocumentoItem


@auditlog.register()
class DocumentoItemRelacion(CreateUpdateMixin):
    """
    Vincula un ítem origen con el ítem generado en el documento destino.
    """

    item_origen = models.ForeignKey(
        DocumentoItem,
        on_delete=models.PROTECT,
        related_name="relaciones_como_origen",
        verbose_name=_("ítem origen"),
        # ForeignKey ya crea índice; no duplicar en Meta.indexes.
    )
    item_destino = models.ForeignKey(
        DocumentoItem,
        on_delete=models.CASCADE,
        related_name="relaciones_como_destino",
        verbose_name=_("ítem destino"),
        # UniqueConstraint ya indexa item_destino; evita índice duplicado.
        db_index=False,
    )
    cantidad_generada = models.DecimalField(
        _("cantidad generada"),
        max_digits=20,
        decimal_places=6,
        default=0,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("relación ítem documento")
        verbose_name_plural = _("relaciones ítem documento")
        ordering = ["id"]
        db_table = "inm_documento_item_relacion"
        constraints = [
            models.UniqueConstraint(
                fields=["item_destino"],
                name="uq_inm_doc_item_rel_destino",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Relación origen={self.item_origen_id} → "
            f"destino={self.item_destino_id} qty={self.cantidad_generada}"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="item_origen_id", titulo="Ítem origen"),
            ExportarColumnaProp(llave="item_destino_id", titulo="Ítem destino"),
            ExportarColumnaProp(llave="cantidad_generada", titulo="Cantidad generada"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []


@receiver(pre_delete, sender=DocumentoItem)
def _liberar_relaciones_antes_borrar_item_destino(
    sender, instance: DocumentoItem, **kwargs
) -> None:
    """
    Si se borra un ítem destino fuera del servicio (admin, CASCADE de documento),
    recalcula el origen antes de que CASCADE elimine la relación .
    """
    # Evitar import circular en carga de apps.
    from ewoa.inventory.services.documento_generacion_service import (
        DocumentoGeneracionService,
    )

    DocumentoGeneracionService.liberar_relaciones_de_item_destino(instance.id)
