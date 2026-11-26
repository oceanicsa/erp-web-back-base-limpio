"""
Modelos — configuración y ejecución de facturación masiva.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento


@auditlog.register()
class FacturacionMasivaParametro(models.Model):
    """
    Parámetros del proceso (singleton lógico por tenant).
    """

    tipo_documento = models.ForeignKey(
        TipoDocumento,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    prefijo = models.CharField(max_length=20, blank=True, default="")
    consecutivo_inicial = models.PositiveIntegerField(null=True, blank=True)
    observacion_predeterminada = models.TextField(blank=True, default="")

    class Meta:
        db_table = "inp_facturacion_masiva_parametro"
        verbose_name = _("Parámetro facturación masiva")
        verbose_name_plural = _("Parámetros facturación masiva")


@auditlog.register()
class FacturacionMasivaTerceroConfig(models.Model):
    """
    Tercero incluido en facturación periódica.
    """

    tercero = models.OneToOneField(
        Tercero,
        on_delete=models.CASCADE,
        related_name="facturacion_masiva_config",
    )
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inp_facturacion_masiva_tercero_config"
        permissions = [
            (
                "gestionar_facturacion_masiva",
                _("Gestionar configuración de facturación masiva"),
            ),
            (
                "generar_facturacion_masiva",
                _("Generar facturación masiva"),
            ),
        ]

    def __str__(self) -> str:
        return f"FactMasivaConfig(tercero={self.tercero_id})"


@auditlog.register()
class FacturacionMasivaTerceroProducto(models.Model):
    """
    Producto a facturar por tercero (cantidad/precio opcionales).
    """

    config = models.ForeignKey(
        FacturacionMasivaTerceroConfig,
        on_delete=models.CASCADE,
        related_name="productos",
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        related_name="+",
    )
    cantidad = models.DecimalField(
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
    )
    precio_unitario = models.DecimalField(
        max_digits=20,
        decimal_places=6,
        null=True,
        blank=True,
    )
    descuento_porcentaje = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    descuento_valor = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    observacion = models.TextField(blank=True, default="")
    orden = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "inp_facturacion_masiva_tercero_producto"
        unique_together = (("config", "producto"),)
        ordering = ("orden", "id")


class FacturacionMasivaPeriodoFacturado(models.Model):
    """
    Trazabilidad: un tercero no se factura dos veces en el mismo periodo.
    """

    tercero = models.ForeignKey(Tercero, on_delete=models.CASCADE, related_name="+")
    anio = models.PositiveSmallIntegerField()
    mes = models.PositiveSmallIntegerField()
    documento = models.ForeignKey(
        Documento,
        on_delete=models.PROTECT,
        related_name="+",
    )
    ejecucion = models.ForeignKey(
        "FacturacionMasivaEjecucion",
        on_delete=models.PROTECT,
        related_name="periodos_facturados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "inp_facturacion_masiva_periodo_facturado"
        unique_together = (("tercero", "anio", "mes"),)


class EstadoFacturacionMasivaEjecucion(models.TextChoices):
    PENDIENTE = "pendiente", _("Pendiente")
    EN_PROCESO = "en_proceso", _("En proceso")
    COMPLETADA = "completada", _("Completada")
    COMPLETADA_CON_ERRORES = "completada_con_errores", _("Terminada con errores")
    ERROR = "error", _("Error")


@auditlog.register()
class FacturacionMasivaEjecucion(models.Model):
    """
    Lote de generación masiva (una ejecución por periodo/disparo).
    """

    usuario_id = models.PositiveIntegerField(_("usuario"))
    fecha_factura = models.DateField()
    anio = models.PositiveSmallIntegerField()
    mes = models.PositiveSmallIntegerField()
    tipo_documento = models.ForeignKey(
        TipoDocumento,
        on_delete=models.PROTECT,
        related_name="+",
    )
    prefijo = models.CharField(max_length=20)
    consecutivo_inicial = models.PositiveIntegerField(null=True, blank=True)
    observacion = models.TextField(blank=True, default="")
    permitir_repetir_periodo = models.BooleanField(
        _("permitir repetir periodo"),
        default=False,
        help_text=_(
            "Si es verdadero, incluye terceros ya facturados en el mes "
            "(sobrescribe la trazabilidad del último documento)."
        ),
    )
    estado = models.CharField(
        max_length=30,
        choices=EstadoFacturacionMasivaEjecucion.choices,
        default=EstadoFacturacionMasivaEjecucion.PENDIENTE,
    )
    total_terceros = models.PositiveIntegerField(default=0)
    procesados = models.PositiveIntegerField(default=0)
    exitos = models.PositiveIntegerField(default=0)
    incidencias = models.PositiveIntegerField(default=0)
    omitidos = models.PositiveIntegerField(default=0)
    valor_facturado = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        default=0,
    )
    mensaje_error = models.TextField(blank=True, default="")
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "inp_facturacion_masiva_ejecucion"
        ordering = ("-creado_en", "-id")


class EstadoFacturacionMasivaDetalle(models.TextChoices):
    PENDIENTE = "pendiente", _("Pendiente")
    OMITIDO = "omitido", _("Omitido")
    CORRECTO = "correcto", _("Correcto")
    ERROR = "error", _("Error")


class FacturacionMasivaEjecucionDetalle(models.Model):
    """
    Resultado por tercero dentro de una ejecución.
    """

    ejecucion = models.ForeignKey(
        FacturacionMasivaEjecucion,
        on_delete=models.CASCADE,
        related_name="detalles",
    )
    tercero = models.ForeignKey(Tercero, on_delete=models.PROTECT, related_name="+")
    config = models.ForeignKey(
        FacturacionMasivaTerceroConfig,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    estado = models.CharField(
        max_length=20,
        choices=EstadoFacturacionMasivaDetalle.choices,
        default=EstadoFacturacionMasivaDetalle.PENDIENTE,
    )
    documento = models.ForeignKey(
        Documento,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    valor_factura = models.DecimalField(
        max_digits=20,
        decimal_places=2,
        null=True,
        blank=True,
    )
    detalle = models.TextField(blank=True, default="")
    procesado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "inp_facturacion_masiva_ejecucion_detalle"
        ordering = ("id",)
        unique_together = (("ejecucion", "tercero"),)
