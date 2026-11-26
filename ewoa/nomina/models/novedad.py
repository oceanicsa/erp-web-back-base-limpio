from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.nomina.models.catalogos import TimestampedModel


@auditlog.register()
class NominaNovedad(TimestampedModel):
    empleado = models.ForeignKey(
        "nomina.Empleado",
        on_delete=models.PROTECT,
        related_name="novedades",
    )
    concepto = models.ForeignKey(
        "nomina.NominaConcepto",
        on_delete=models.PROTECT,
        related_name="novedades",
    )
    fecha_inicio = models.DateField()
    fecha_fin = models.DateField()
    cantidad = models.DecimalField(
        max_digits=20, decimal_places=6, null=True, blank=True
    )
    valor = models.DecimalField(
        max_digits=20, decimal_places=6, null=True, blank=True
    )
    valor_resuelto = models.DecimalField(
        max_digits=20, decimal_places=6, null=True, blank=True
    )
    observacion = models.CharField(max_length=255, blank=True, default="")
    generada_por_detalle = models.ForeignKey(
        "nomina.NominaDetalle",
        on_delete=models.SET_NULL,
        verbose_name=_("generada por el detalle"),
        related_name="novedades_generadas",
        null=True,
        blank=True,
    )
    origen_novedad = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        verbose_name=_("novedad de origen"),
        related_name="saldos_generados",
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "nomina"
        db_table = "nomina_novedad"
        verbose_name = _("nómina novedad")
        verbose_name_plural = _("nómina novedades")
        ordering = ["-fecha_fin", "-id"]
        indexes = [
            models.Index(fields=["empleado", "fecha_inicio", "fecha_fin"]),
            models.Index(fields=["fecha_inicio", "fecha_fin"]),
        ]

    def __str__(self) -> str:
        return (
            f"{self.empleado_id} {self.concepto_id} "
            f"{self.fecha_inicio}–{self.fecha_fin}"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="empleado.identificacion",
                titulo="Identificación",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="empleado.nombre_completo",
                titulo="Empleado",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="concepto.codigo",
                titulo="Concepto",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="fecha_inicio",
                titulo="Inicio",
                ancho_porcentaje=10,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="fecha_fin",
                titulo="Fin",
                ancho_porcentaje=10,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="cantidad",
                titulo="Cantidad",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="valor_resuelto",
                titulo="Valor",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="observacion",
                titulo="Observación",
                ancho_porcentaje=12,
            ),
        ]

    class MetaForm:
        fields = {
            "empleado": {"posicion": 1, "row": 1, "cols": 6, "required": True},
            "concepto": {"posicion": 2, "row": 1, "cols": 6, "required": True},
            "fecha_inicio": {"posicion": 3, "row": 2, "cols": 4, "required": True},
            "fecha_fin": {"posicion": 4, "row": 2, "cols": 4, "required": True},
            "cantidad": {"posicion": 5, "row": 2, "cols": 4, "required": False},
            "valor": {"posicion": 6, "row": 3, "cols": 4, "required": False},
            "observacion": {"posicion": 7, "row": 3, "cols": 8, "required": False},
        }
