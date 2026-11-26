from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    DescripcionModel,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.grupo import Grupo


class EstadoPreparacionChoices(models.IntegerChoices):
    PENDIENTE = 0, _("Pendiente")
    PREPARADO = 1, _("Preparado/Listo")


@auditlog.register()
class PosKdsSeccion(DescripcionModel, CreateUpdateMixin):
    """Sección KDS para el módulo POS.

    No pueden existir dos secciones con la misma descripción. Al adicionar siempre queda
    en estado activa.
    """

    bodega = models.ForeignKey(
        to=Bodega,
        on_delete=models.RESTRICT,
        verbose_name=_("bodega"),
        related_name="kds_secciones",
        null=True,
        blank=True,
    )
    impresora_id = models.PositiveBigIntegerField(
        _("id impresora"),
        null=True,
        blank=True,
    )
    nombre_impresora = models.CharField(
        _("nombre impresora"),
        max_length=255,
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "pos"
        verbose_name = _("sección KDS")
        verbose_name_plural = _("secciones KDS")
        ordering = ["descripcion"]
        db_table = "pos_kds_seccion"
        indexes = [
            models.Index(fields=["descripcion"]),
            models.Index(fields=["activo"]),
        ]

    def __str__(self) -> str:
        return self.descripcion

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        """
        Columnas para exportación Excel/PDF.
        """
        return [
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=40,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=20),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Creado",
                ancho_porcentaje=20,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Actualizado",
                ancho_porcentaje=20,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="bodega_id",
                titulo="Bodega (id)",
                ancho_porcentaje=12,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        """
        Campos para importación desde Excel.
        """
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
            CampoDescripcionTipoImportar(
                llave="bodega_id", titulo="Bodega (id)", tipo=int
            ),
        ]


@auditlog.register()
class PosKdsGrupoSeccion(models.Model):
    """Asociación entre sección KDS y grupo.

    Un mismo grupo puede estar en secciones de bodegas distintas. Por bodega, un grupo
    solo puede asociarse a una sección KDS (pareja única grupo+bodega). Los grupos deben
    estar activos al asignar (validación en servicio).
    """

    seccion = models.ForeignKey(
        to=PosKdsSeccion,
        on_delete=models.CASCADE,
        verbose_name=_("sección KDS"),
        related_name="grupos_seccion",
    )
    bodega = models.ForeignKey(
        to=Bodega,
        on_delete=models.RESTRICT,
        verbose_name=_("bodega"),
        related_name="+",
    )
    grupo = models.ForeignKey(
        to=Grupo,
        on_delete=models.CASCADE,
        verbose_name=_("grupo"),
        related_name="kds_grupos_seccion",
    )

    class Meta:
        app_label = "pos"
        verbose_name = _("grupo sección KDS")
        verbose_name_plural = _("grupos sección KDS")
        db_table = "pos_kds_grupo_seccion"
        indexes = [
            models.Index(fields=["seccion"]),
            models.Index(fields=["grupo"]),
            models.Index(fields=["bodega"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["grupo", "bodega"],
                name="pos_kds_gruposeccion_grupo_bodega_uniq",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.seccion_id:
            self.bodega_id = PosKdsSeccion.objects.values_list(
                "bodega_id", flat=True
            ).get(pk=self.seccion_id)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.seccion} - {self.grupo}"


class PosKdsItemInfo(CreateUpdateMixin):
    """Información de un item KDS.

    ``hora_lista``: instante en que la estación marcó la línea como preparada.
    ``hora_completada``: reservado para un cierre posterior (p. ej. entrega/mesa).
    """

    documento_item = models.ForeignKey(
        to="inventory.DocumentoItem",
        on_delete=models.CASCADE,
        verbose_name=_("documento item"),
        related_name="documentos_items_info",
    )
    estado_preparacion = models.IntegerField(
        choices=EstadoPreparacionChoices.choices,
        default=EstadoPreparacionChoices.PENDIENTE,
    )
    fin_preparacion = models.DateTimeField(_("fin preparación"), null=True, blank=True)
    hora_lista = models.DateTimeField(_("hora lista"), null=True, blank=True)
    hora_completada = models.DateTimeField(_("hora completada"), null=True, blank=True)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="documento_item_id",
                titulo="Documento ítem",
                ancho_porcentaje=18,
            ),
            ExportarColumnaProp(
                llave="estado_preparacion",
                titulo="Estado preparación",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="fin_preparacion",
                titulo="Fin preparación",
                ancho_porcentaje=18,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="hora_lista",
                titulo="Hora lista",
                ancho_porcentaje=18,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="hora_completada",
                titulo="Hora completada",
                ancho_porcentaje=18,
                es_fecha=True,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Creado",
                ancho_porcentaje=20,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Actualizado",
                ancho_porcentaje=20,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="documento_item_id",
                titulo="Documento ítem",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="estado_preparacion",
                titulo="Estado preparación",
                tipo=int,
            ),
        ]

    class Meta:
        app_label = "pos"
        verbose_name = _("información item KDS")
        verbose_name_plural = _("información items KDS")
        ordering = ["documento_item"]
        db_table = "pos_kds_item_info"
        indexes = [
            models.Index(fields=["documento_item"]),
        ]


class PosKdsItemEliminado(CreateUpdateMixin):
    """Línea eliminada del documento después de haber sido comandada al KDS.

    Permite avisar en cocina de forma persistente (registro + WebSocket).
    """

    documento = models.ForeignKey(
        to="inventory.Documento",
        on_delete=models.CASCADE,
        verbose_name=_("documento"),
        related_name="kds_items_eliminados",
    )
    producto_grupo_id = models.PositiveIntegerField(
        _("grupo producto (snapshot)"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_(
            "ID del grupo del producto al eliminar; filtra qué sección KDS ve el aviso."
        ),
    )
    producto_cod = models.CharField(
        _("código producto"),
        max_length=100,
        blank=True,
        default="",
    )
    producto_desc = models.CharField(
        _("descripción producto"),
        max_length=500,
        blank=True,
        default="",
    )
    cantidad = models.DecimalField(
        _("cantidad"),
        max_digits=20,
        decimal_places=6,
    )
    observaciones = models.TextField(_("observaciones"), blank=True, default="")

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="documento_id",
                titulo="Documento",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="producto_grupo_id",
                titulo="Grupo",
                ancho_porcentaje=8,
            ),
            ExportarColumnaProp(
                llave="producto_cod",
                titulo="Código",
                ancho_porcentaje=12,
            ),
            ExportarColumnaProp(
                llave="producto_desc",
                titulo="Producto",
                ancho_porcentaje=24,
            ),
            ExportarColumnaProp(
                llave="cantidad",
                titulo="Cant.",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="observaciones",
                titulo="Observaciones",
                ancho_porcentaje=16,
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
                ancho_porcentaje=6,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Creado",
                ancho_porcentaje=12,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="documento_id",
                titulo="Documento",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="producto_grupo_id",
                titulo="Grupo",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="producto_cod",
                titulo="Código",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="producto_desc",
                titulo="Producto",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cantidad",
                titulo="Cant.",
                tipo=float,
            ),
            CampoDescripcionTipoImportar(
                llave="observaciones",
                titulo="Observaciones",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="activo",
                titulo="Activo",
                tipo=bool,
            ),
        ]

    class Meta:
        app_label = "pos"
        verbose_name = _("ítem KDS eliminado")
        verbose_name_plural = _("ítems KDS eliminados")
        ordering = ["id"]
        db_table = "pos_kds_item_eliminado"
        indexes = [
            models.Index(fields=["documento"]),
        ]

    def __str__(self) -> str:
        return f"{self.documento_id} — {self.producto_desc or self.producto_cod}"
