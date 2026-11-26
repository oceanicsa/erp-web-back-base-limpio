"""Activos fijos sujetos a depreciación (BD empresa).

Un activo referencia una regla del catálogo (tipo: edificio, vehículo, etc.),
define valor inicial/residual, método y cuentas contables. El valor en libros
se actualiza cada vez que se guarda un periodo en ``DepreciacionPeriodo``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import List

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.contabilidad.services.depreciacion_constants import (
    EstadoActivoFijoDepreciacionChoices,
    MetodoDepreciacionChoices,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class ActivoFijoDepreciacion(models.Model):
    """
    Activo depreciable de la empresa.

    Tabla: ``ctp_activo_fijo_depreciacion``.
    """

    regla_depreciacion = models.ForeignKey(
        "contabilidad.ReglaDepreciacionActivoFijo",
        on_delete=models.PROTECT,
        related_name="activos_fijos_depreciacion",
        verbose_name=_("tipo de activo"),
    )
    activo_fijo = models.OneToOneField(
        "contabilidad.ActivoFijo",
        on_delete=models.PROTECT,
        related_name="config_depreciacion",
        verbose_name=_("activo fijo"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_(
            "Maestro operativo. Un activo solo puede tener una configuración "
            "de depreciación vigente."
        ),
    )
    descripcion = models.CharField(_("descripción"), max_length=250)
    fecha_adquisicion = models.DateField(_("fecha adquisición"))
    valor_inicial = models.DecimalField(
        _("valor inicial"),
        max_digits=21,
        decimal_places=6,
    )
    valor_residual = models.DecimalField(
        _("valor residual"),
        max_digits=21,
        decimal_places=6,
        default=Decimal("0"),
    )
    vida_util_meses = models.PositiveIntegerField(_("vida útil (meses)"))
    metodo_depreciacion = models.PositiveSmallIntegerField(
        _("método depreciación"),
        choices=MetodoDepreciacionChoices.choices,
    )
    cuenta_gasto = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="activos_fijos_depreciacion_gasto",
        verbose_name=_("cuenta gasto"),
    )
    cuenta_acumulada = models.ForeignKey(
        "contabilidad.PlanDeCuentas",
        on_delete=models.PROTECT,
        related_name="activos_fijos_depreciacion_acumulada",
        verbose_name=_("cuenta acumulada"),
    )
    valor_libros = models.DecimalField(
        _("valor en libros"),
        max_digits=21,
        decimal_places=6,
    )
    meses_depreciados = models.PositiveIntegerField(
        _("meses depreciados"),
        default=0,
    )
    estado = models.PositiveSmallIntegerField(
        _("estado"),
        choices=EstadoActivoFijoDepreciacionChoices.choices,
        default=EstadoActivoFijoDepreciacionChoices.ACTIVO,
        db_index=True,
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="activos_fijos_depreciacion_creados",
        verbose_name=_("creado por"),
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "contabilidad"
        db_table = "ctp_activo_fijo_depreciacion"
        verbose_name = _("activo fijo depreciación")
        verbose_name_plural = _("activos fijos depreciación")
        ordering = ["descripcion", "id"]
        permissions = [
            ("activofijodepreciacion_export", _("Exportar activos fijos")),
            ("activofijodepreciacion_print", _("Imprimir activos fijos")),
            ("depreciacionperiodo_generate", _("Calcular/guardar depreciaciones")),
            ("depreciacionperiodo_account", _("Contabilizar depreciaciones")),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["activo_fijo"],
                condition=models.Q(activo_fijo__isnull=False),
                name="uniq_activo_fijo_depreciacion_maestro",
            ),
        ]

    def __str__(self) -> str:
        return self.descripcion

    @property
    def meses_depreciacion_texto(self) -> str:
        return f"{self.meses_depreciados} / {self.vida_util_meses}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=22,
            ),
            ExportarColumnaProp(
                llave="regla_depreciacion.descripcion",
                titulo="Tipo",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="valor_inicial",
                titulo="Valor inicial",
                ancho_porcentaje=12,
                es_numero_formateado=True,
                cantidad_decimales=2,
                alineacion=3,
            ),
            ExportarColumnaProp(
                llave="valor_libros",
                titulo="Valor en libros",
                ancho_porcentaje=12,
                es_numero_formateado=True,
                cantidad_decimales=2,
                alineacion=3,
            ),
            ExportarColumnaProp(
                llave="meses_depreciacion_texto",
                titulo="Meses",
                ancho_porcentaje=8,
                alineacion=2,
            ),
            ExportarColumnaProp(
                llave="get_metodo_depreciacion_display",
                titulo="Método",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="get_estado_display",
                titulo="Estado",
                ancho_porcentaje=8,
                alineacion=2,
            ),
        ]

    @classmethod
    def optimizar_queryset_exportar(cls, queryset):
        return queryset.select_related("regla_depreciacion")
