# -*- coding: utf-8 -*-
"""Detalle de retenciones (RF/RI) por documento × grupo/gasto."""

from __future__ import annotations

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


class TipoDocumentoImpuestoChoices(models.TextChoices):
    RETEFUENTE = "retefuente", _("Retención en la fuente")
    RETEICA = "reteica", _("Retención ICA")


class OrigenDocumentoImpuestoChoices(models.TextChoices):
    GRUPO = "grupo", _("Grupo de producto")
    GASTO = "gasto", _("Gasto")
    EMPRESA = "empresa", _("Configuración empresa (ICA global)")
    MANUAL = "manual", _("Captura manual")
    ORQUESTADOR = "orquestador", _("Cálculo automático")


@auditlog.register()
class DocumentoImpuesto(models.Model):
    """
    Línea de retención fiscal del documento (RF / RI) ligada a grupo o gasto.

    Tabla: ``inm_documento_impuesto`` (BD tenant).
    """

    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    documento = models.ForeignKey(
        "inventory.Documento",
        on_delete=models.CASCADE,
        related_name="impuestos_retencion",
        verbose_name=_("documento"),
        db_index=True,
    )
    tipo = models.CharField(
        _("tipo"),
        max_length=20,
        choices=TipoDocumentoImpuestoChoices.choices,
        db_index=True,
    )
    grupo = models.ForeignKey(
        "inventory.Grupo",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documento_impuestos",
        verbose_name=_("grupo de producto"),
    )
    gasto = models.ForeignKey(
        "inventory.Gasto",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documento_impuestos",
        verbose_name=_("gasto"),
    )
    concepto_retencion = models.ForeignKey(
        "contabilidad.ConceptoRetencion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documento_impuestos",
        verbose_name=_("concepto de retención"),
    )
    base = models.DecimalField(
        _("base"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    porcentaje = models.DecimalField(
        _("porcentaje"),
        max_digits=10,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
        help_text=_("Tarifa aplicada (p. ej. 2.500000 = 2.5%)."),
    )
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=6,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    origen = models.CharField(
        _("origen"),
        max_length=20,
        choices=OrigenDocumentoImpuestoChoices.choices,
        default=OrigenDocumentoImpuestoChoices.ORQUESTADOR,
    )
    es_declarante = models.BooleanField(
        _("tercero declarante al calcular"),
        default=False,
    )

    class Meta:
        app_label = "inventory"
        db_table = "inm_documento_impuesto"
        verbose_name = _("impuesto / retención de documento")
        verbose_name_plural = _("impuestos / retenciones de documento")
        ordering = ["documento_id", "tipo", "id"]
        indexes = [
            models.Index(
                fields=["documento", "tipo"],
                name="inm_doc_imp_doc_tipo_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Doc {self.documento_id} {self.tipo} "
            f"grupo={self.grupo_id} gasto={self.gasto_id} = {self.valor}"
        )

    def serializar_api(self) -> dict:
        return {
            "id": self.pk,
            "documento": self.documento_id,
            "tipo": self.tipo,
            "tipo_desc": self.get_tipo_display(),
            "grupo": self.grupo_id,
            "grupo_desc": (
                getattr(self.grupo, "descripcion", "") if self.grupo_id else ""
            ),
            "gasto": self.gasto_id,
            "gasto_nombre": getattr(self.gasto, "nombre", "") if self.gasto_id else "",
            "concepto_retencion": self.concepto_retencion_id,
            "concepto_retencion_desc": (
                getattr(self.concepto_retencion, "concepto", "")
                if self.concepto_retencion_id
                else ""
            ),
            "base": str(self.base),
            "porcentaje": str(self.porcentaje),
            "valor": str(self.valor),
            "origen": self.origen,
            "es_declarante": self.es_declarante,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
