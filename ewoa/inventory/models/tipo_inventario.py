from typing import Any, List

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    DescripcionCreateUpdateMixin,
    crear_campo_importar_con_choices,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.errors.errores_tipo_inventario import (
    TipoInventarioInactiveError,
    TipoInventarioNotFoundError,
)


class TipoInventarioClasificacionChoices(models.IntegerChoices):
    NO_DEFINIDO = 0, _("No definido")
    MERCANCIA = 1, _("Mercancía")
    SERVICIO = 2, _("Servicio")
    MATERIA_PRIMA = 3, _("Materia prima")
    ACTIVO_FIJO = 4, _("Activo fijo")


@auditlog.register()
class TipoDeInventario(DescripcionCreateUpdateMixin):
    controla_inventario = models.BooleanField(
        _("controla inventario"),
        default=False,
        blank=False,
        null=False,
    )
    es_servicio = models.BooleanField(
        _("es servicio"),
        default=False,
        blank=False,
        null=False,
    )
    es_activo_fijo = models.BooleanField(
        _("es activo fijo"),
        default=False,
        blank=False,
        null=False,
    )
    es_insumo = models.BooleanField(
        _("es insumo"),
        default=False,
        blank=False,
        null=False,
    )
    es_producto_final = models.BooleanField(
        _("es producto final"),
        default=False,
        blank=False,
        null=False,
    )
    es_combo = models.BooleanField(
        _("es combo"),
        default=False,
        blank=False,
        null=False,
    )
    concepto_compra = models.SmallIntegerField(
        _("concepto compra"),
        choices=ConceptoCompraChoices.choices,
        default=ConceptoCompraChoices.NINGUNO,
        blank=False,
        null=False,
    )
    tipo_inventario = models.SmallIntegerField(
        _("tipo inventario"),
        choices=TipoInventarioClasificacionChoices.choices,
        default=TipoInventarioClasificacionChoices.NO_DEFINIDO,
        blank=False,
        null=False,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("tipo de inventario")
        verbose_name_plural = _("tipos de inventario")
        ordering = ["descripcion"]
        db_table = "inp_tipo_inventario"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    def __str__(self):
        return f"{self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def concepto_compra_desc(self) -> str:
        return ConceptoCompraChoices(self.concepto_compra).label

    @staticmethod
    def obtener_tipo_inventario_activo(tipo_inventario_id: int) -> "TipoDeInventario":
        """Obtiene un tipo de inventario activo por ID o lanza el error correspondiente."""
        tipo = TipoDeInventario.objects.filter(pk=tipo_inventario_id).first()
        if tipo is None:
            raise TipoInventarioNotFoundError()
        if not tipo.activo:
            raise TipoInventarioInactiveError()
        return tipo

    @staticmethod
    def resolver_tipo_inventario_activo(tipo_id: Any) -> "TipoDeInventario":
        """Convierte el identificador recibido y delega en obtener_tipo_inventario_activo."""
        try:
            pk = int(tipo_id)
        except (TypeError, ValueError) as exc:
            raise TipoInventarioNotFoundError() from exc
        return TipoDeInventario.obtener_tipo_inventario_activo(pk)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="tipo_inventario", titulo="Tipo inventario"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="controla_inventario", titulo="Controla inventario"
            ),
            ExportarColumnaProp(llave="es_servicio", titulo="Es servicio"),
            ExportarColumnaProp(llave="es_activo_fijo", titulo="Es activo fijo"),
            ExportarColumnaProp(llave="es_insumo", titulo="Es insumo"),
            ExportarColumnaProp(llave="es_producto_final", titulo="Es producto final"),
            ExportarColumnaProp(llave="es_combo", titulo="Es combo"),
            ExportarColumnaProp(llave="concepto_compra_desc", titulo="Concepto compra"),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha creación",
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha actualización",
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            crear_campo_importar_con_choices(
                llave="tipo_inventario",
                titulo="Tipo inventario",
                tipo=int,
                choices_class=TipoInventarioClasificacionChoices,
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
            CampoDescripcionTipoImportar(
                llave="controla_inventario",
                titulo="Controla inventario",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="es_servicio", titulo="Es servicio", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="es_activo_fijo", titulo="Es activo fijo", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="es_insumo", titulo="Es insumo", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="es_producto_final", titulo="Es producto final", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="es_combo", titulo="Es combo", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="concepto_compra",
                titulo="Concepto compra (0=Ninguno, 1=Compras, 2=Servicios, 3=Honorarios, 4=Arrendamientos)",
                tipo=int,
            ),
        ]
