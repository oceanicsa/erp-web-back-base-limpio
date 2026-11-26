import uuid
from decimal import Decimal
from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionModel,
    CreateUpdateMixin,
    DescripcionCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp


class ValoresMetodoDePagoDian(models.IntegerChoices):
    SIN_DEFINIR = 0, _("Sin Definir")
    CONTADO = 1, _("Contado")
    CREDITO = 2, _("Crédito")


class MedioPagoDian(CodigoDescripcionModel):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    faclatam_id = models.IntegerField(validators=[MinValueValidator(1)])
    descripcion = models.CharField(
        _("descripción"), max_length=250, null=False, blank=False
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("medio de pago Dian")
        verbose_name_plural = _("medios de pago Dian")
        ordering = ["codigo"]


@auditlog.register()
class FormaDePago(DescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    solicitar_numero_autorizacion = models.BooleanField(
        _("solicitar número de autorización"), default=False
    )
    para_compras = models.BooleanField(_("para compras"), default=False)
    para_ventas = models.BooleanField(_("para ventas"), default=False)
    es_efectivo = models.BooleanField(_("es efectivo"), default=False)
    medio_pago_dian = models.ForeignKey(
        to=MedioPagoDian,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="formas_de_pago",
        verbose_name=_("medio de pago Dian"),
    )
    metodo_pago_dian = models.SmallIntegerField(
        choices=ValoresMetodoDePagoDian.choices,
        default=ValoresMetodoDePagoDian.SIN_DEFINIR,
    )
    codigo_externo = models.CharField(
        _("código externo"), max_length=250, blank=True, null=True
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("forma de pago")
        verbose_name_plural = _("formas de pago")
        ordering = ["descripcion", "codigo_externo"]
        db_table = "ttp_forma_pago"
        indexes = [
            models.Index(fields=["descripcion"]),
        ]

    def __str__(self) -> str:
        return f"{self.descripcion}"

    @property
    def display_name(self) -> str:
        return str(self)

    @property
    def metodo_pago_descripcion(self) -> str:
        return str(ValoresMetodoDePagoDian(self.metodo_pago_dian).label)

    @property
    def plazos_dias_valor(self) -> int:
        """Devuelve el valor del plazo (días) del primer plazo relacionado, o 0 si no hay plazos."""
        primer_plazo = self.plazos.first()
        return primer_plazo.plazo if primer_plazo else 0

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="descripcion",
                titulo="Descripción",
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
            ),
            ExportarColumnaProp(
                llave="solicitar_numero_autorizacion",
                titulo="Solicitar número de autorización",
            ),
            ExportarColumnaProp(
                llave="para_compras",
                titulo="Para compras",
            ),
            ExportarColumnaProp(
                llave="para_ventas",
                titulo="Para ventas",
            ),
            ExportarColumnaProp(
                llave="es_efectivo",
                titulo="Es efectivo",
            ),
            ExportarColumnaProp(
                llave="medio_pago_dian.codigo",
                titulo="Medio de pago Dian",
            ),
            ExportarColumnaProp(
                llave="metodo_pago_descripcion",
                titulo="Método de pago Dian",
            ),
            ExportarColumnaProp(
                llave="plazos_dias_valor",
                titulo="Plazos dias",
            ),
            ExportarColumnaProp(
                llave="codigo_externo",
                titulo="Código externo",
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Fecha de creación",
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Fecha de actualización",
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="solicitar_numero_autorizacion",
                titulo="Solicitar número de autorización",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="para_compras",
                titulo="Para compras",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="para_ventas",
                titulo="Para ventas",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="es_efectivo",
                titulo="Es efectivo",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="medio_pago_dian_codigo", titulo="Medio de pago Dian", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="metodo_pago_dian", titulo="Método de pago Dian", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="plazos_dias_valor",
                titulo="Plazo días",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="codigo_externo", titulo="Código externo", tipo=str
            ),
        ]


class FormaDePagoPlazo(CreateUpdateMixin):
    forma_de_pago = models.ForeignKey(
        to=FormaDePago,
        on_delete=models.CASCADE,
        verbose_name=_("forma de pago"),
        blank=False,
        null=False,
        related_name="plazos",
    )
    plazo = models.PositiveSmallIntegerField(
        verbose_name=_("plazo"),
        blank=False,
        null=False,
    )

    porcentaje_valor = models.DecimalField(
        verbose_name=_("porcentaje valor"),
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        blank=False,
        null=False,
    )
    porcentaje_iva = models.DecimalField(
        verbose_name=_("porcentaje iva"),
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        blank=False,
        null=False,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("forma de pago plazo")
        verbose_name_plural = _("formas de pago plazo")
        ordering = ["forma_de_pago", "plazo"]
        db_table = "ttp_forma_pago_plazo"
        indexes = [
            models.Index(fields=["forma_de_pago"]),
        ]

    def __str__(self) -> str:
        return f"{self.forma_de_pago} - {self.plazo}"

    @property
    def display_name(self) -> str:
        return str(self)

    def __repr__(self) -> str:
        return f"FormaDePagoPlazo(forma_de_pago={self.forma_de_pago}, plazo={self.plazo}, porcentaje_valor={self.porcentaje_valor}, porcentaje_iva={self.porcentaje_iva})"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="forma_de_pago.descripcion",
                titulo="Forma de pago",
            ),
            ExportarColumnaProp(
                llave="forma_de_pago.activo",
                titulo="Activo",
            ),
            ExportarColumnaProp(
                llave="plazo",
                titulo="Plazo",
            ),
            ExportarColumnaProp(
                llave="porcentaje_valor",
                titulo="Porcentaje valor",
            ),
            ExportarColumnaProp(
                llave="porcentaje_iva",
                titulo="Porcentaje iva",
            ),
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
                llave="forma_de_pago_descripcion", titulo="Forma de pago", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="forma_de_pago_activo", titulo="Activo", tipo=bool
            ),
            CampoDescripcionTipoImportar(llave="plazo", titulo="Plazo", tipo=int),
            CampoDescripcionTipoImportar(
                llave="porcentaje_valor", titulo="Porcentaje valor", tipo=Decimal
            ),
            CampoDescripcionTipoImportar(
                llave="porcentaje_iva", titulo="Porcentaje iva", tipo=Decimal
            ),
        ]
