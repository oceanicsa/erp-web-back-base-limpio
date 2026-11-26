import uuid
from decimal import Decimal
from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionCreateUpdateMixin,
    CreateUpdateMixin,
    DescripcionCreateUpdateMixin,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.core.utils.validators import validar_descripcion


class TipoNotaChoices(models.TextChoices):
    CREDITO = "C", "Crédito"
    DEBITO = "D", "Débito"


@auditlog.register()
class DianTarifaIva(DescripcionCreateUpdateMixin):
    descripcion = models.CharField(
        _("descripción"),
        max_length=250,
        blank=False,
        null=False,
        validators=[validar_descripcion],
    )
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    porcentaje = models.DecimalField(
        _("porcentaje"),
        decimal_places=2,
        max_digits=5,
        null=False,
        blank=False,
        validators=[MaxValueValidator(100), MinValueValidator(0)],
    )
    exento = models.BooleanField(_("es exento"), default=False)
    excluido = models.BooleanField(_("es excluido"), default=False)

    class Meta:
        app_label = "inventory"
        ordering = ["porcentaje"]
        verbose_name = _("Tarifa de impuesto al valor agregado Dian")
        verbose_name_plural = _("Tarifas de impuesto al valor agregado Dian")
        indexes = [
            models.Index(fields=["porcentaje"]),
        ]
        db_table = "ttp_dian_tarifa_iva"

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return str(self.descripcion)

    def __repr__(self):
        return f"DianTarifaIva(descripcion={self.descripcion}, porcentaje={self.porcentaje}, exento={self.exento}, excluido={self.excluido})"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(
                llave="porcentaje",
                titulo="Porcentaje",
                cantidad_decimales=2,
            ),
            ExportarColumnaProp(
                llave="exento",
                titulo="Exento",
            ),
            ExportarColumnaProp(llave="excluido", titulo="Excluido"),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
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
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="porcentaje", titulo="Porcentaje", tipo=Decimal
            ),
            CampoDescripcionTipoImportar(llave="exento", titulo="Exento", tipo=bool),
            CampoDescripcionTipoImportar(
                llave="excluido", titulo="Excluido", tipo=bool
            ),
        ]


@auditlog.register()
class DianTarifaInc(DescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    porcentaje = models.DecimalField(
        _("porcentaje"),
        decimal_places=2,
        max_digits=5,
        null=False,
        blank=False,
        unique=True,
        validators=[MaxValueValidator(100), MinValueValidator(0)],
    )

    def __str__(self):
        return f"{self.descripcion} ({self.porcentaje}%)"

    def __repr__(self):
        return f"DianTarifaInc(descripcion={self.descripcion}, porcentaje={self.porcentaje})"

    class Meta:
        app_label = "inventory"
        ordering = ["porcentaje"]
        verbose_name = _("tarifa de impuesto nacional al consumo Dian")
        verbose_name_plural = _("tarifas de impuesto nacional al consumo Dian")
        indexes = [
            models.Index(fields=["porcentaje"]),
        ]
        db_table = "ttp_dian_tarifa_inc"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(
                llave="porcentaje",
                titulo="Porcentaje",
                cantidad_decimales=2,
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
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
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="porcentaje", titulo="Porcentaje", tipo=Decimal
            ),
        ]


@auditlog.register()
class DianIbuaImpuesto(DescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    orden = models.SmallIntegerField(_("orden"), unique=True, null=False, blank=False)

    def __str__(self):
        return f"{self.descripcion} ({self.orden})"

    def __repr__(self):
        return f"DianIbuaImpuesto(descripcion={self.descripcion}, orden={self.orden})"

    class Meta:
        app_label = "inventory"
        ordering = ["orden"]
        verbose_name = _("tarifa de Impuesto a las bebidas azucaradas Dian")
        verbose_name_plural = _("tarifas de Impuesto a las bebidas azucaradas Dian")
        unique_together = [["orden", "descripcion"]]
        db_table = "ttp_dian_ibua_impuesto"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(
                llave="orden",
                titulo="Orden",
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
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
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="orden", titulo="Orden", tipo=int),
        ]


@auditlog.register()
class DianIbuaTarifa(CreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    anio = models.SmallIntegerField(
        _("anio"),
        null=False,
        blank=False,
        validators=[MaxValueValidator(3000), MinValueValidator(2025)],
    )
    ibua_rango_gramo = models.ForeignKey(
        "inventory.DianIbuaImpuesto",
        on_delete=models.CASCADE,
        verbose_name=_("rango de gramos"),
        null=False,
        blank=False,
    )
    tarifa = models.DecimalField(
        _("tarifa"),
        decimal_places=2,
        max_digits=5,
        null=False,
        blank=False,
        validators=[MaxValueValidator(100), MinValueValidator(0)],
    )

    def __str__(self):
        return f"{self.anio} ({self.ibua_rango_gramo.descripcion})"

    def __repr__(self):
        return f"DianIbuaTarifa(anio={self.anio}, ibua_rango_gramo={self.ibua_rango_gramo}, tarifa={self.tarifa})"

    class Meta:
        app_label = "inventory"
        ordering = ["anio"]
        verbose_name = _("tarifa de Impuesto a las bebidas azucaradas Dian")
        verbose_name_plural = _("tarifas de Impuesto a las bebidas azucaradas Dian")
        unique_together = [["anio", "ibua_rango_gramo"]]
        db_table = "ttp_dian_ibua_tarifa"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="anio",
                titulo="Año",
            ),
            ExportarColumnaProp(
                llave="ibua_rango_gramo.descripcion",
                titulo="Rango de gramos",
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
            ),
            ExportarColumnaProp(
                llave="tarifa",
                titulo="Tarifa",
                cantidad_decimales=2,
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
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(
                llave="ibua_rango_gramo_descripcion",
                titulo="Rango de gramos",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(llave="tarifa", titulo="Tarifa", tipo=Decimal),
        ]


@auditlog.register()
class DianIcuiTarifa(CreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    anio = models.SmallIntegerField(
        _("anio"),
        unique=True,
        null=False,
        blank=False,
        validators=[MaxValueValidator(3000), MinValueValidator(2025)],
    )
    tarifa = models.DecimalField(
        _("tarifa"),
        decimal_places=2,
        max_digits=5,
        null=False,
        blank=False,
    )

    def __str__(self):
        return f"{self.anio} - {self.tarifa}"

    def __repr__(self):
        return f"DianIcuiTarifa(anio={self.anio}, tarifa={self.tarifa})"

    class Meta:
        app_label = "inventory"
        ordering = ["anio"]
        verbose_name = _(
            "tarifa de Impuesto a los Productos Comestibles Ultraprocesados Dian"
        )
        verbose_name_plural = _(
            "tarifas de Impuesto a los Productos Comestibles Ultraprocesados Dian"
        )
        db_table = "ttp_dian_icui_tarifa"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="anio",
                titulo="Año",
            ),
            ExportarColumnaProp(
                llave="activo",
                titulo="Activo",
            ),
            ExportarColumnaProp(
                llave="tarifa",
                titulo="Tarifa",
                cantidad_decimales=2,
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
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(llave="tarifa", titulo="Tarifa", tipo=Decimal),
        ]


@auditlog.register()
class DianMotivosNotasDC(models.Model):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    tipo_nota = models.CharField(
        _("tipo de nota"), max_length=10, choices=TipoNotaChoices.choices
    )
    codigo = models.CharField(_("código"), max_length=10, null=False, blank=False)
    descripcion = models.CharField(
        _("descripción"), max_length=250, null=False, blank=False
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("motivo de nota de crédito Dian")
        verbose_name_plural = _("motivos de nota de crédito Dian")
        db_table = "ttp_dian_motivos_notas_dc"
        indexes = [
            models.Index(fields=["tipo_nota", "codigo"]),
        ]

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    def __repr__(self):
        return f"DianMotivosNotasDC(codigo={self.codigo}, descripcion={self.descripcion}, tipo_nota={self.tipo_nota})"


@auditlog.register()
class DianTiposOperaciones(models.Model):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    codigo = models.CharField(_("código"), max_length=10, null=False, blank=False)
    descripcion = models.CharField(
        _("descripción"), max_length=250, null=False, blank=False
    )
    faclatam_id = models.IntegerField(_("id faclatam"), null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = _("tipo de operación Dian")
        verbose_name_plural = _("tipos de operación Dian")
        db_table = "ttp_dian_tipos_de_operacion"
        indexes = [
            models.Index(fields=["codigo"]),
        ]

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    def __repr__(self):
        return f"DianTiposOperaciones(codigo={self.codigo}, descripcion={self.descripcion}, faclatam_id={self.faclatam_id})"


@auditlog.register()
class DianMotivoNotaAjusteDocSoporte(CodigoDescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    activo = models.BooleanField(_("activo"), default=True, null=True, blank=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("motivo de nota de ajuste de documento de soporte Dian")
        verbose_name_plural = _(
            "motivos de nota de ajuste de documento de soporte Dian"
        )
        db_table = "ttp_dian_motivo_nota_ajuste_ds"
        ordering = ["codigo"]

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
        ]

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}"

    def __repr__(self):
        return f"DianMotivoNotaAjusteDocSoporte(codigo={self.codigo}, descripcion={self.descripcion}, activo={self.activo})"


@auditlog.register()
class DianTiposImpuestoLicorTipo(DescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("tipo de impuesto licor tipo Dian")
        verbose_name_plural = _("tipos de impuesto licor tipo Dian")
        db_table = "ttp_dian_impuesto_licor_tipo"
        ordering = ["descripcion"]

    def __str__(self):
        return f"{self.descripcion}"

    def __repr__(self):
        return f"DianTiposImpuestoLicorTipo(descripcion={self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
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
        ]


@auditlog.register()
class DianImpuestoLicorTarifa(CreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    anio = models.SmallIntegerField(
        _("anio"),
        null=False,
        blank=False,
        validators=[MaxValueValidator(3000), MinValueValidator(2025)],
    )
    impuesto_licor_tipo = models.ForeignKey(
        to=DianTiposImpuestoLicorTipo,
        on_delete=models.CASCADE,
        verbose_name=_("tipo de impuesto licor"),
        null=False,
        blank=False,
        related_name="impuesto_licor_tarifa_impuesto_licor_tipo",
    )
    tarifa = models.DecimalField(
        _("tarifa"),
        decimal_places=2,
        max_digits=5,
        null=False,
        blank=False,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        app_label = "inventory"
        ordering = ["anio"]
        verbose_name = _("tarifa de impuesto licor Dian")
        verbose_name_plural = _("tarifas de impuesto licor Dian")
        db_table = "ttp_dian_impuesto_licor_tarifa"
        unique_together = [["anio", "impuesto_licor_tipo"]]

    def __str__(self):
        return f"{self.anio} - {self.impuesto_licor_tipo.descripcion}"

    def __repr__(self):
        return f"DianImpuestoLicorTarifa(anio={self.anio}, impuesto_licor_tipo={self.impuesto_licor_tipo}, tarifa={self.tarifa})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(
                llave="impuesto_licor_tipo.descripcion", titulo="Tipo de impuesto licor"
            ),
            ExportarColumnaProp(llave="tarifa", titulo="Tarifa", cantidad_decimales=2),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha creación", es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo="Fecha actualización", es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(
                llave="impuesto_licor_tipo_descripcion",
                titulo="Tipo de impuesto licor",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(llave="tarifa", titulo="Tarifa", tipo=Decimal),
        ]


@auditlog.register()
class DianImpuestoCigarrilloTarifa(CreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    anio = models.SmallIntegerField(
        _("anio"),
        null=False,
        blank=False,
        validators=[MaxValueValidator(3000), MinValueValidator(2025)],
        unique=True,
    )
    # numeric(7,2): 5 dígitos enteros + 2 decimales (máx. 99.999,99)
    tarifa = models.DecimalField(
        _("tarifa"),
        decimal_places=2,
        max_digits=7,
        null=False,
        blank=False,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        app_label = "inventory"
        ordering = ["anio"]
        verbose_name = _("tarifa de impuesto cigarrillo Dian")
        verbose_name_plural = _("tarifas de impuesto cigarrillo Dian")
        db_table = "ttp_dian_impuesto_cigarrillo_tarifa"

    def __str__(self):
        return f"{self.anio} - {self.tarifa}"

    def __repr__(self):
        return f"DianImpuestoCigarrilloTarifa(anio={self.anio}, tarifa={self.tarifa})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(llave="tarifa", titulo="Tarifa", cantidad_decimales=2),
            ExportarColumnaProp(
                llave="created_at", titulo="Fecha creación", es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo="Fecha actualización", es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(llave="tarifa", titulo="Tarifa", tipo=Decimal),
        ]
