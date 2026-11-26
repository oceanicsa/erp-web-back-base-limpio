from decimal import Decimal
from typing import Any, Dict, List

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionCreateUpdateMixin,
    CreateUpdateMixin,
)
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.utils.exporter_excel_pdf import ExportarAlineacion, ExportarColumnaProp
from ewoa.inventory.models.grupo import EcommerceMostrarChoices, Grupo, Subgrupo
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaTarifa,
    DianTarifaInc,
    DianTarifaIva,
    DianTiposImpuestoLicorTipo,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.users.fields import Base64Field


class AIUComponenteChoices(models.TextChoices):
    Ninguno = "Ninguno", _("Ninguno")
    Administracion = "A", _("Administracion")
    Imprevisto = "I", _("Imprevisto")
    Utilidad = "U", _("Utilidad")


class ProductoEtiqueta(models.Model):
    etiqueta = models.CharField(
        _("etiqueta"), max_length=50, unique=True, null=False, blank=False
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("producto etiqueta")
        verbose_name_plural = _("productos etiquetados")
        ordering = ["etiqueta"]
        db_table = "inp_producto_etiqueta"
        indexes = [
            models.Index(fields=["etiqueta"]),
        ]

    def __str__(self):
        return self.etiqueta

    def __repr__(self):
        return f"ProductoEtiqueta(id={self.id}, etiqueta={self.etiqueta})"

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class Producto(CodigoDescripcionCreateUpdateMixin):
    codigo = models.SlugField(_("código"), max_length=100, unique=True)
    unidad_medida = models.ForeignKey(
        to=UnidadDeMedida,
        on_delete=models.RESTRICT,
        verbose_name=_("unidad de medida"),
        related_name="producto_unidad_medida",
        null=True,
        blank=True,
    )
    grupo = models.ForeignKey(
        to=Grupo,
        on_delete=models.RESTRICT,
        verbose_name=_("grupo"),
        related_name="producto_grupo",
        null=True,
        blank=True,
    )
    subgrupo = models.ForeignKey(
        to=Subgrupo,
        on_delete=models.RESTRICT,
        verbose_name=_("subgrupo"),
        related_name="producto_subgrupo",
        null=True,
        blank=True,
    )
    tipo_inventario = models.ForeignKey(
        to=TipoDeInventario,
        on_delete=models.RESTRICT,
        verbose_name=_("tipo de inventario"),
        related_name="producto_tipo_inventario",
        null=True,
        blank=True,
    )
    tarifa_iva = models.ForeignKey(
        to=DianTarifaIva,
        on_delete=models.RESTRICT,
        verbose_name=_("tarifa de iva"),
        related_name="producto_tarifa_iva",
        null=False,
        blank=False,
    )
    tarifa_inc = models.ForeignKey(
        to=DianTarifaInc,
        on_delete=models.RESTRICT,
        verbose_name=_("tarifa de inc"),
        related_name="producto_tarifa_inc",
        null=True,
        blank=True,
    )
    tarifa_ibua = models.ForeignKey(
        to=DianIbuaTarifa,
        on_delete=models.RESTRICT,
        verbose_name=_("tarifa de ibua"),
        related_name="producto_tarifa_ibua",
        null=True,
        blank=True,
    )
    referencia = models.CharField(
        _("referencia"),
        max_length=250,
        null=True,
        blank=True,
    )
    codigo_externo = models.CharField(
        _("código externo (ERP Pyme)"),
        max_length=50,
        blank=True,
        default="",
        help_text=_("Código del producto en Oceanic ERP Pyme (mapeo sistext)."),
    )
    detalles = models.CharField(
        _("detalles"),
        max_length=500,
        null=True,
        blank=True,
        help_text=_("Breve descripción de qué es el producto"),
    )
    maneja_existencias = models.BooleanField(
        _("maneja existencias"), default=True, blank=False, null=False
    )
    usar_en_facturacion = models.BooleanField(
        _("usar en facturación"), default=True, blank=False, null=False
    )
    fecha_creacion = models.DateField(_("fecha de creación"), null=True, blank=True)
    costo_ultimo = models.DecimalField(
        _("costo ultimo"),
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        default=0,
    )
    contenido_mililitros = models.DecimalField(
        _("contenido en mililitros"),
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        default=0,
    )
    icui_aplica = models.BooleanField(
        _("icui aplica"), default=False, blank=False, null=False
    )
    aiu_componente = models.CharField(
        _("icui valor"),
        choices=AIUComponenteChoices.choices,
        null=True,
        blank=True,
    )
    aiu_suma = models.BooleanField(
        _("aiu suma"), default=False, blank=False, null=False
    )
    es_kit = models.BooleanField(_("es kit"), default=False, blank=False, null=False)
    costo_adicional = models.DecimalField(
        _("costo adicional kit"),
        max_digits=12,
        decimal_places=4,
        null=False,
        blank=False,
        default=0,
        help_text=_(
            "Valor fijo por unidad del kit (empaque, mano de obra, etc.) "
            "sumado al costo de los componentes."
        ),
    )
    foto = Base64Field(
        _("foto"),
        null=True,
        blank=True,
    )
    etiquetas = models.ManyToManyField(
        to=ProductoEtiqueta,
        verbose_name=_("etiquetas"),
        related_name="productos_etiqueta",
        blank=True,
    )
    con_impuesto_licor = models.BooleanField(
        _("con impuesto licor"), default=False, blank=False, null=False
    )
    tipo_impuesto_licor = models.ForeignKey(
        to=DianTiposImpuestoLicorTipo,
        on_delete=models.RESTRICT,
        verbose_name=_("tipo de impuesto licor"),
        related_name="producto_tipo_impuesto_licor",
        null=True,
        blank=True,
    )
    grado_alcohol = models.DecimalField(
        _("grado de alcohol"),
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        default=0,
    )
    con_impuesto_cigarrillo = models.BooleanField(
        _("con impuesto cigarrillo"), default=False, blank=False, null=False
    )
    cantidad_de_unidades = models.DecimalField(
        _("cantidad de unidades"),
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        default=0,
    )
    ecommerce_mostrar = models.PositiveSmallIntegerField(
        _("visibilidad e-commerce"),
        choices=EcommerceMostrarChoices.choices,
        null=True,
        blank=True,
        default=None,
        help_text=_(
            "1=publicar en WooCommerce, 2=sincronizar como borrador, "
            "vacío/null=no aplica."
        ),
    )
    peso_kg = models.DecimalField(
        _("peso (kg)"),
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
        default=None,
        help_text=_("Peso para envío a WooCommerce (campo weight)."),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("producto")
        verbose_name_plural = _("productos")
        ordering = ["descripcion", "codigo"]
        indexes = [
            models.Index(fields=["descripcion"]),
            models.Index(fields=["codigo"]),
            models.Index(fields=["referencia"]),
        ]
        db_table = "inp_producto"
        permissions = [
            (
                "view_producto_precios",
                _("Puede ver y editar precios de productos"),
            ),
            (
                "view_producto_costos",
                _("Puede ver costos de productos"),
            ),
            (
                "view_dashboard_balance_negocio",
                _("Puede ver balance ¿Cómo va mi negocio? en dashboard"),
            ),
        ]

    def formato_display_completo(self) -> str:
        """Descripción - código y referencia solo si tiene valor."""
        base = f"{self.descripcion} - {self.codigo}"
        referencia = (self.referencia or "").strip()
        if referencia:
            return f"{base} - {referencia}"
        return base

    def __str__(self):
        return self.formato_display_completo()

    def __repr__(self):
        return f"Producto(id={self.id}, descripcion={self.descripcion} - {self.codigo})"

    @property
    def display_name(self) -> str:
        return self.formato_display_completo()

    def clean(self):
        """
        Valida que los campos numéricos sean positivos.
        """
        if not self.tarifa_iva_id:
            raise ValidationError({"tarifa_iva": _("La tarifa de IVA es obligatoria.")})

        if self.con_impuesto_licor and not self.tipo_impuesto_licor_id:
            raise ValidationError(
                {
                    "tipo_impuesto_licor": _(
                        "El tipo de impuesto licor es obligatorio cuando "
                        "'Con impuesto licor' está activo."
                    )
                }
            )

        if self.costo_ultimo is not None and self.costo_ultimo < Decimal("0"):
            raise ValidationError(
                {"costo_ultimo": "El costo último debe ser un valor positivo o cero."}
            )
        if self.costo_adicional is not None and self.costo_adicional < Decimal("0"):
            raise ValidationError(
                {
                    "costo_adicional": (
                        "El costo adicional debe ser un valor positivo o cero."
                    )
                }
            )

        if (
            self.contenido_mililitros is not None
            and self.contenido_mililitros < Decimal("0")
        ):
            raise ValidationError(
                {
                    "contenido_mililitros": (
                        "El contenido en mililitros debe ser un valor positivo o cero."
                    ),
                }
            )

    def save(self, *args, **kwargs):
        """
        Sobrescribe save para ejecutar clean antes de guardar.
        """
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def codigos_barra_export(self) -> str:
        codigos = [cb.codigo_barra for cb in self.producto_codigo_barra.all()]
        return ", ".join(codigos)

    @property
    def precio_venta_export(self) -> Decimal:
        """
        Precio de venta (lista #1) para impresión/exportación.
        """
        from ewoa.inventory.services.dashboard_service import (
            PRECIO_LISTA_INVENTARIO_KPI,
        )

        precios_activos = [p for p in self.producto_precio.all() if p.activo]
        if not precios_activos:
            return Decimal("0")

        for precio in precios_activos:
            if precio.numero_precio == PRECIO_LISTA_INVENTARIO_KPI:
                return precio.precio

        return min(precios_activos, key=lambda p: p.numero_precio).precio

    @property
    def costo_promedio_export(self) -> Decimal:
        from django.db.models import Sum

        from ewoa.inventory.models.documentos import SaldoProducto

        ultimo_periodo = (
            SaldoProducto.objects.filter(producto_id=self.pk)
            .order_by("-anio", "-mes")
            .values("anio", "mes")
            .first()
        )
        if not ultimo_periodo:
            return Decimal("0")

        totales = SaldoProducto.objects.filter(
            producto_id=self.pk,
            anio=ultimo_periodo["anio"],
            mes=ultimo_periodo["mes"],
        ).aggregate(
            saldo=Sum("saldo_total"),
            costo=Sum("costo_total"),
        )
        saldo = totales["saldo"] or Decimal("0")
        costo = totales["costo"] or Decimal("0")
        if saldo > 0:
            return (costo / saldo).quantize(Decimal("0.000001"))
        return Decimal("0")

    @classmethod
    def optimizar_queryset_exportar(cls, queryset):
        return queryset.select_related(
            "unidad_medida",
            "grupo",
            "subgrupo",
            "tarifa_iva",
            "tarifa_inc",
            "tarifa_ibua",
            "tipo_impuesto_licor",
        ).prefetch_related("producto_codigo_barra", "producto_precio")

    @classmethod
    def obtener_columnas_imprimir(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="descripcion", titulo="Nombre"),
            ExportarColumnaProp(llave="grupo.descripcion", titulo="Grupo"),
            ExportarColumnaProp(llave="subgrupo.descripcion", titulo="Subgrupo"),
            ExportarColumnaProp(
                llave="unidad_medida.descripcion", titulo="Unidad de Medida"
            ),
            ExportarColumnaProp(
                llave="precio_venta_export",
                titulo="Precio de Venta",
                es_numero_formateado=True,
                alineacion=ExportarAlineacion.DERECHA,
            ),
            ExportarColumnaProp(
                llave="costo_ultimo",
                titulo="Costo",
                es_numero_formateado=True,
                alineacion=ExportarAlineacion.DERECHA,
            ),
            ExportarColumnaProp(
                llave="tarifa_iva.porcentaje",
                titulo="Iva",
                es_numero_formateado=True,
                alineacion=ExportarAlineacion.DERECHA,
            ),
            ExportarColumnaProp(
                llave="maneja_existencias", titulo="Maneja Existencias"
            ),
        ]

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(
                llave="codigo_externo",
                titulo="Código externo ERP Pyme",
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="unidad_medida.descripcion", titulo="Unidad de medida"
            ),
            ExportarColumnaProp(llave="grupo.descripcion", titulo="Grupo"),
            ExportarColumnaProp(llave="subgrupo.descripcion", titulo="Subgrupo"),
            ExportarColumnaProp(llave="referencia", titulo="Referencia"),
            ExportarColumnaProp(llave="detalles", titulo="Detalles"),
            ExportarColumnaProp(
                llave="maneja_existencias", titulo="Maneja existencias"
            ),
            ExportarColumnaProp(
                llave="usar_en_facturacion", titulo="Usar en facturación"
            ),
            ExportarColumnaProp(llave="tarifa_iva.descripcion", titulo="Tarifa de iva"),
            ExportarColumnaProp(llave="tarifa_inc.descripcion", titulo="Tarifa de inc"),
            ExportarColumnaProp(llave="tarifa_ibua.anio", titulo="Tarifa de ibua"),
            ExportarColumnaProp(llave="costo_ultimo", titulo="Costo ultimo"),
            ExportarColumnaProp(
                llave="codigos_barra_export", titulo="Código de barras"
            ),
            ExportarColumnaProp(llave="costo_promedio_export", titulo="Costo promedio"),
            ExportarColumnaProp(
                llave="contenido_mililitros", titulo="Contenido en mililitros"
            ),
            ExportarColumnaProp(llave="icui_aplica", titulo="ICUI aplica"),
            ExportarColumnaProp(llave="aiu_componente", titulo="AIU componente"),
            ExportarColumnaProp(llave="aiu_suma", titulo="AIU suma"),
            ExportarColumnaProp(llave="es_kit", titulo="Es kit"),
            ExportarColumnaProp(
                llave="con_impuesto_licor", titulo="Con impuesto licor", tipo=bool
            ),
            ExportarColumnaProp(
                llave="tipo_impuesto_licor.descripcion",
                titulo="Tipo de impuesto licor",
                tipo=str,
            ),
            ExportarColumnaProp(llave="grado_alcohol", titulo="Grado de alcohol"),
            ExportarColumnaProp(
                llave="con_impuesto_cigarrillo",
                titulo="Con impuesto cigarrillo",
                tipo=bool,
            ),
            ExportarColumnaProp(
                llave="cantidad_de_unidades",
                titulo="Unidades por empaque",
                tipo=Decimal,
            ),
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
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str, obligatorio=True
            ),
            CampoDescripcionTipoImportar(
                llave="precio",
                titulo="Precio",
                tipo=Decimal,
            ),
            CampoDescripcionTipoImportar(
                llave="unidad_medida_descripcion", titulo="Unidad de medida", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="grupo_descripcion", titulo="Grupo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="subgrupo_descripcion", titulo="Subgrupo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="tarifa_iva_descripcion",
                titulo="Tarifa de iva",
                tipo=str,
                obligatorio=True,
            ),
            CampoDescripcionTipoImportar(
                llave="tarifa_inc_descripcion", titulo="Tarifa de inc", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="referencia", titulo="Referencia", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="detalles", titulo="Detalles", tipo=str),
            CampoDescripcionTipoImportar(
                llave="maneja_existencias", titulo="Maneja existencias", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="costo_ultimo", titulo="Costo ultimo", tipo=Decimal
            ),
            CampoDescripcionTipoImportar(
                llave="contenido_mililitros",
                titulo="Contenido en mililitros",
                tipo=Decimal,
            ),
            CampoDescripcionTipoImportar(
                llave="con_impuesto_cigarrillo",
                titulo="Con impuesto cigarrillo",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="cantidad_de_unidades",
                titulo="Unidades por empaque",
                tipo=Decimal,
            ),
        ]

    @classmethod
    def obtener_filas_ejemplo_importar(cls) -> List[Dict[str, Any]]:
        return [
            {
                "descripcion": "Arroz premium 1 kg",
                "precio": 4500,
                "unidad_medida_descripcion": "Unidad",
                "grupo_descripcion": "Abarrotes",
                "subgrupo_descripcion": "Granos",
                "tarifa_iva_descripcion": "19",
                "tarifa_inc_descripcion": "",
                "referencia": "REF-001",
                "detalles": "Producto de ejemplo para importación",
                "maneja_existencias": True,
                "costo_ultimo": 3200,
                "contenido_mililitros": "",
                "con_impuesto_cigarrillo": False,
                "cantidad_de_unidades": "",
            },
        ]


@auditlog.register()
class ProductoCodigoBarra(models.Model):
    producto = models.ForeignKey(
        to=Producto,
        on_delete=models.CASCADE,
        verbose_name=_("producto"),
        related_name="producto_codigo_barra",
        null=False,
        blank=False,
    )
    codigo_barra = models.CharField(
        _("codigo de barra"), max_length=200, null=False, blank=False, unique=True
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("producto codigo barra")
        verbose_name_plural = _("productos codigo barra")
        ordering = ["producto", "codigo_barra"]
        db_table = "inp_producto_codigo_barra"
        indexes = [
            models.Index(fields=["producto"]),
            models.Index(fields=["codigo_barra"]),
        ]

    def __str__(self):
        return f"{self.producto.descripcion} - {self.codigo_barra}"

    def __repr__(self):
        return (
            f"ProductoCodigoBarra(id={self.id}, "
            f"producto={self.producto.descripcion}, codigo_barra={self.codigo_barra})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class ProductoPrecio(models.Model):
    producto = models.ForeignKey(
        to=Producto,
        on_delete=models.CASCADE,
        verbose_name=_("producto"),
        related_name="producto_precio",
        null=False,
        blank=False,
    )
    numero_precio = models.PositiveSmallIntegerField(
        _("numero de precio"), null=False, blank=False
    )
    precio = models.DecimalField(
        _("precio"), max_digits=12, decimal_places=4, null=False, blank=False
    )
    activo = models.BooleanField(_("activo"), default=True, null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = _("producto precio")
        verbose_name_plural = _("productos precio")
        ordering = ["producto", "precio"]
        db_table = "inp_producto_precio"
        unique_together = [["producto", "numero_precio"]]
        indexes = [
            models.Index(fields=["producto"]),
        ]

    def __str__(self):
        return f"{self.producto.descripcion} - {self.numero_precio} - {self.precio}"

    def __repr__(self):
        return (
            f"ProductoPrecio(id={self.id}, producto={self.producto.descripcion}, "
            f"numero_precio={self.numero_precio}, precio={self.precio})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PrecioEtiqueta(models.Model):
    numero_precio = models.PositiveSmallIntegerField(
        _("numero de precio"), null=False, blank=False, unique=True
    )
    etiqueta = models.CharField(_("etiqueta"), max_length=50, null=False, blank=False)
    activo = models.BooleanField(_("activo"), default=True, null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = _("precio etiqueta")
        verbose_name_plural = _("precios etiquetados")
        ordering = ["numero_precio", "etiqueta"]
        db_table = "inp_precio_etiqueta"
        indexes = [
            models.Index(fields=["numero_precio"]),
        ]

    def __str__(self):
        return f"{self.numero_precio} - {self.etiqueta}"

    def __repr__(self):
        return (
            f"PrecioEtiqueta(id={self.id}, numero_precio={self.numero_precio}, "
            f"etiqueta={self.etiqueta})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PapProducto(models.Model):
    # Campos básicos
    codigo = models.SlugField(_("código"), max_length=100)
    descripcion = models.CharField(_("descripción"), max_length=250)

    # Relaciones ForeignKey
    # Nota: Estos campos permiten NULL para ser consistentes con el modelo Producto
    unidad_medida = models.ForeignKey(
        to=UnidadDeMedida,
        on_delete=models.RESTRICT,
        verbose_name=_("unidad de medida"),
        related_name="pap_producto_unidad_medida",
        null=True,
        blank=True,
    )
    grupo = models.ForeignKey(
        to=Grupo,
        on_delete=models.RESTRICT,
        verbose_name=_("grupo"),
        related_name="pap_producto_grupo",
        null=True,
        blank=True,
    )
    subgrupo = models.ForeignKey(
        to=Subgrupo,
        on_delete=models.RESTRICT,
        verbose_name=_("subgrupo"),
        related_name="pap_producto_subgrupo",
        null=True,
        blank=True,
    )
    tipo_inventario = models.ForeignKey(
        to=TipoDeInventario,
        on_delete=models.RESTRICT,
        verbose_name=_("tipo de inventario"),
        related_name="pap_producto_tipo_inventario",
        null=True,
        blank=True,
    )
    tarifa_iva = models.ForeignKey(
        to=DianTarifaIva,
        on_delete=models.RESTRICT,
        verbose_name=_("tarifa de iva"),
        related_name="pap_producto_tarifa_iva",
        null=True,
        blank=True,
    )
    tarifa_inc = models.ForeignKey(
        to=DianTarifaInc,
        on_delete=models.RESTRICT,
        verbose_name=_("tarifa de inc"),
        related_name="pap_producto_tarifa_inc",
        null=True,
        blank=True,
    )
    tarifa_ibua = models.ForeignKey(
        to=DianIbuaTarifa,
        on_delete=models.RESTRICT,
        verbose_name=_("tarifa de ibua"),
        related_name="pap_producto_tarifa_ibua",
        null=True,
        blank=True,
    )

    # Campos adicionales
    referencia = models.CharField(
        _("referencia"),
        max_length=250,
        null=True,
        blank=True,
    )
    activo = models.BooleanField(_("activo"), default=True)
    maneja_existencias = models.BooleanField(_("maneja existencias"), default=True)
    usar_en_facturacion = models.BooleanField(_("usar en facturación"), default=True)
    fecha_creacion = models.DateField(_("fecha creación"), null=True, blank=True)
    costo_ultimo = models.DecimalField(
        _("costo último"), max_digits=12, decimal_places=4, null=True, blank=True
    )
    contenido_mililitros = models.DecimalField(
        _("contenido mililitros"), max_digits=6, decimal_places=2, null=True, blank=True
    )
    icui_aplica = models.BooleanField(_("ICUI aplica"), default=False)
    aiu_componente = models.CharField(
        _("AIU componente"),
        max_length=10,
        choices=AIUComponenteChoices.choices,
        default=AIUComponenteChoices.Ninguno,
    )
    aiu_suma = models.BooleanField(_("AIU suma"), default=False)
    es_kit = models.BooleanField(_("es kit"), default=False)
    con_impuesto_licor = models.BooleanField(_("con impuesto licor"), default=False)
    tipo_impuesto_licor = models.ForeignKey(
        to=DianTiposImpuestoLicorTipo,
        on_delete=models.RESTRICT,
        verbose_name=_("tipo de impuesto licor"),
        related_name="pap_producto_tipo_impuesto_licor",
        null=True,
        blank=True,
    )
    grado_alcohol = models.DecimalField(
        _("grado de alcohol"), max_digits=6, decimal_places=2, null=True, blank=True
    )
    con_impuesto_cigarrillo = models.BooleanField(
        _("con impuesto cigarrillo"), default=False
    )
    cantidad_de_unidades = models.DecimalField(
        _("cantidad de unidades"), max_digits=6, decimal_places=2, null=True, blank=True
    )
    foto = Base64Field(
        _("foto"),
        null=True,
        blank=True,
    )

    # Campos de auditoría
    created_at = models.DateTimeField(_("fecha creación"), auto_now_add=True)
    updated_at = models.DateTimeField(_("fecha actualización"), auto_now=True)

    # Campos específicos de papelera
    deleted_at = models.DateTimeField(_("fecha eliminación"), auto_now_add=True)
    deleted_by = models.CharField(
        _("eliminado por"), max_length=100, blank=True, null=True
    )
    producto = models.IntegerField(
        _("producto"),
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("papelera producto")
        verbose_name_plural = _("papeleras productos")
        ordering = ["descripcion", "codigo"]
        db_table = "pap_producto"
        indexes = [
            models.Index(fields=["producto"]),
        ]

    def __str__(self):
        return f"{self.descripcion} - {self.codigo}"

    def __repr__(self):
        return (
            f"PapProducto(id={self.id}, codigo={self.codigo}, "
            f"descripcion={self.descripcion})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PapProductoCodigoBarra(models.Model):
    codigo_barra = models.IntegerField(
        _("codigo de barra"),
        null=False,
        blank=False,
    )
    producto = models.ForeignKey(
        to=PapProducto,
        on_delete=models.CASCADE,
        verbose_name=_("producto"),
        related_name="papelera_producto_codigo_barra",
    )
    codigo_de_barra = models.CharField(
        _("codigo de barra"), max_length=200, null=False, blank=False
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("papelera producto codigo barra")
        verbose_name_plural = _("papeleras productos codigo barra")
        ordering = ["producto", "codigo_barra"]
        db_table = "pap_producto_codigo_barra"
        indexes = [
            models.Index(fields=["producto"]),
            models.Index(fields=["codigo_barra"]),
        ]

    def __str__(self):
        return f"{self.producto.descripcion} - {self.codigo_barra}"

    def __repr__(self):
        return (
            f"PapProductoCodigoBarra(id={self.id}, "
            f"producto={self.producto.descripcion}, codigo_barra={self.codigo_barra})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PapProductoPrecio(models.Model):
    producto_precio = models.IntegerField(
        _("precio"),
        null=False,
        blank=False,
    )
    producto = models.IntegerField(
        _("producto"),
        null=False,
        blank=False,
    )
    numero_precio = models.PositiveSmallIntegerField(
        _("numero de precio"), null=False, blank=False
    )
    precio = models.DecimalField(
        _("precio"), max_digits=12, decimal_places=4, null=False, blank=False
    )
    activo = models.BooleanField(_("activo"), default=True, null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = _("papelera producto precio")
        verbose_name_plural = _("papeleras productos precio")
        ordering = ["producto", "numero_precio"]
        db_table = "pap_producto_precio"
        indexes = [
            models.Index(fields=["producto"]),
            models.Index(fields=["producto_precio"]),
        ]

    def __str__(self):
        return f"{self.producto} - {self.numero_precio} - {self.precio}"

    def __repr__(self):
        return (
            f"PapProductoPrecio(id={self.id}, producto={self.producto}, "
            f"numero_precio={self.numero_precio}, precio={self.precio})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PapPrecioEtiqueta(models.Model):
    precio_etiqueta = models.IntegerField(
        _("precio etiqueta"),
        null=False,
        blank=False,
    )
    numero_precio = models.PositiveSmallIntegerField(
        _("numero de precio"), null=False, blank=False
    )
    etiqueta = models.CharField(_("etiqueta"), max_length=50, null=False, blank=False)
    activo = models.BooleanField(_("activo"), default=True, null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = _("papelera precio etiqueta")
        verbose_name_plural = _("papeleras precios etiquetados")
        ordering = ["precio_etiqueta", "numero_precio"]
        db_table = "pap_precio_etiqueta"
        indexes = [
            models.Index(fields=["precio_etiqueta"]),
        ]

    def __str__(self):
        return f"{self.precio_etiqueta} - {self.etiqueta}"

    def __repr__(self):
        return (
            f"PapPrecioEtiqueta(id={self.id}, precio_etiqueta={self.precio_etiqueta}, "
            f"etiqueta={self.etiqueta})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PapProductoEtiqueta(models.Model):
    producto_etiqueta = models.IntegerField(
        _("producto etiqueta"),
        null=False,
        blank=False,
    )
    producto = models.IntegerField(
        _("producto"),
        null=False,
        blank=False,
    )
    etiqueta = models.CharField(_("etiqueta"), max_length=50, null=False, blank=False)
    activo = models.BooleanField(_("activo"), default=True, null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = _("papelera producto etiqueta")
        verbose_name_plural = _("papeleras productos etiquetados")
        ordering = ["producto", "etiqueta"]
        db_table = "pap_producto_etiqueta"
        indexes = [
            models.Index(fields=["producto"]),
            models.Index(fields=["producto_etiqueta"]),
        ]

    def __str__(self):
        return f"{self.producto} - {self.etiqueta}"

    def __repr__(self):
        return (
            f"PapProductoEtiqueta(id={self.id}, producto={self.producto}, "
            f"etiqueta={self.etiqueta})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class KitComponente(CreateUpdateMixin):
    producto_kit = models.ForeignKey(
        to=Producto,
        on_delete=models.CASCADE,
        verbose_name=_("producto"),
        related_name="producto_kit",
        null=False,
        blank=False,
    )
    producto_componente = models.ForeignKey(
        to=Producto,
        on_delete=models.RESTRICT,
        verbose_name=_("producto componente"),
        related_name="producto_componente",
        null=False,
        blank=False,
    )
    cantidad = models.DecimalField(
        _("cantidad"), max_digits=12, decimal_places=5, null=False, blank=False
    )
    activo = models.BooleanField(_("activo"), default=True, null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = _("producto kit")
        verbose_name_plural = _("productos kit")
        ordering = ["producto_kit", "producto_componente"]
        unique_together = [["producto_kit", "producto_componente"]]
        db_table = "inp_producto_kit_componente"
        indexes = [
            models.Index(fields=["producto_kit"]),
        ]

    def __str__(self):
        kit = self.producto_kit.descripcion
        comp = self.producto_componente.descripcion
        return f"{kit} - {comp} - {self.cantidad}"

    def __repr__(self):
        return (
            f"KitComponente(id={self.id}, producto_kit={self.producto_kit.codigo}, "
            f"producto_componente={self.producto_componente.codigo}, "
            f"cantidad={self.cantidad})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="producto_kit.codigo", titulo="Producto kit"),
            ExportarColumnaProp(
                llave="producto_componente.codigo", titulo="Producto componente"
            ),
            ExportarColumnaProp(llave="cantidad", titulo="Cantidad"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="producto_kit_codigo",
                titulo="Producto kit",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="producto_componente_codigo",
                titulo="Producto componente",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="cantidad",
                titulo="Cantidad",
                tipo=Decimal,
            ),
        ]
