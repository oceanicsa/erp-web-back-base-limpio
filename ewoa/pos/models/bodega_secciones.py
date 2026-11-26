from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.validators import normalizar_descripcion, validar_descripcion
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.models.tipo_documento import TipoDocumento


@auditlog.register()
class PosBodegaConfiguracion(models.Model):
    """
    Configuración POS asociada a una bodega (punto de venta).
    """

    bodega = models.OneToOneField(
        to=Bodega,
        on_delete=models.CASCADE,
        related_name="pos_bodega_configuracion",
        verbose_name=_("bodega"),
    )

    tipo_de_documento = models.ForeignKey(
        to=TipoDocumento,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="pos_bodega_configuraciones",
        verbose_name=_("tipo de documento"),
    )
    vendedor = models.ForeignKey(
        to=Vendedores,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="pos_bodega_configuraciones",
        verbose_name=_("vendedor"),
    )
    grupo = models.ForeignKey(
        to=Grupo,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="pos_bodega_configuraciones",
        verbose_name=_("grupo"),
    )
    forma_de_pago = models.ForeignKey(
        to=FormaDePago,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="pos_bodega_configuraciones",
        verbose_name=_("forma de pago"),
    )

    seccion_bodega = models.ForeignKey(
        to="pos.posseccionbodega",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="bodega_configuracion",
        verbose_name=_("sección bodega"),
    )
    impresora_id = models.PositiveBigIntegerField(
        _("ID impresora PrintNode (monedero)"),
        blank=True,
        null=True,
    )
    nombre_impresora = models.CharField(
        _("nombre impresora PrintNode"),
        max_length=255,
        blank=True,
        null=True,
    )
    monedero_pin = models.PositiveSmallIntegerField(
        _("pin cajón monedero"),
        default=0,
        help_text=_("0 = conector pin 2, 1 = conector pin 5 (comando ESC p)."),
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "pos"
        db_table = "pos_bodega_configuracion"
        verbose_name = _("bodega configuración POS")
        verbose_name_plural = _("bodegas configuración POS")


@auditlog.register()
class PosSeccionBodega(CreateUpdateMixin):
    """
    Sección dentro de una bodega para POS.
    """

    bodega = models.ForeignKey(
        to=Bodega,
        on_delete=models.RESTRICT,
        related_name="secciones_pos_bodega",
        verbose_name=_("bodega"),
    )

    descripcion = models.CharField(
        _("descripción"),
        max_length=50,
        validators=[validar_descripcion],
        blank=False,
        null=False,
    )

    ubicacion = models.CharField(
        _("ubicación"),
        max_length=50,
        blank=True,
        null=True,
    )

    capacidad_mesas = models.IntegerField(
        _("capacidad mesas"),
        validators=[MinValueValidator(0)],
        default=0,
    )

    prefijo = models.CharField(
        _("prefijo"),
        max_length=50,
        blank=True,
        null=True,
    )

    class Meta:
        app_label = "pos"
        db_table = "pos_seccion_bodega"
        verbose_name = _("sección bodega POS")
        verbose_name_plural = _("secciones bodega POS")
        ordering = ["descripcion"]
        indexes = [
            models.Index(fields=["bodega"]),
            models.Index(fields=["descripcion"]),
        ]
        unique_together = (("bodega", "descripcion"),)

    def clean(self):
        super().clean()
        if self.descripcion:
            self.descripcion = normalizar_descripcion(self.descripcion)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        """Columnas mínimas para exportación Excel/PDF."""
        return [
            ExportarColumnaProp(
                llave="bodega_id", titulo="Bodega", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=25
            ),
            ExportarColumnaProp(
                llave="ubicacion", titulo="Ubicación", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="capacidad_mesas", titulo="Capacidad mesas", ancho_porcentaje=20
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="created_at", titulo="Creado", ancho_porcentaje=10, es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Actualizado",
                ancho_porcentaje=10,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="bodega", titulo="Bodega", tipo=int),
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="ubicacion", titulo="Ubicación", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="capacidad_mesas", titulo="Capacidad mesas", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class PosSeccionMesa(CreateUpdateMixin):
    """
    Sección de mesas dentro de una sección de bodega.
    (CRUD posterior; se usa ahora solo para validar SECBOD_005)
    """

    seccion_bodega = models.ForeignKey(
        to="pos.posseccionbodega",
        on_delete=models.RESTRICT,
        related_name="secciones_mesa",
        verbose_name=_("sección bodega"),
    )

    descripcion = models.CharField(
        _("descripción"),
        max_length=50,
        validators=[validar_descripcion],
        blank=False,
        null=False,
    )

    capacidad = models.IntegerField(
        _("capacidad"),
        validators=[MinValueValidator(0)],
        default=0,
    )

    class Meta:
        app_label = "pos"
        db_table = "pos_seccion_mesa"
        verbose_name = _("sección mesa POS")
        verbose_name_plural = _("secciones mesa POS")
        ordering = ["descripcion"]
        indexes = [
            models.Index(fields=["seccion_bodega"]),
            models.Index(fields=["descripcion"]),
        ]
        unique_together = (("seccion_bodega", "descripcion"),)

    def clean(self):
        super().clean()
        if self.descripcion:
            self.descripcion = normalizar_descripcion(self.descripcion)

    @classmethod
    def obtener_columnas_exportar(cls) -> list[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="seccion_bodega_id",
                titulo="Sección bodega",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
                ancho_porcentaje=30,
            ),
            ExportarColumnaProp(
                llave="capacidad",
                titulo="Capacidad",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="created_at", titulo="Creado", ancho_porcentaje=10, es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Actualizado",
                ancho_porcentaje=10,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> list[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="seccion_bodega",
                titulo="Sección bodega",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="capacidad", titulo="Capacidad", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]
