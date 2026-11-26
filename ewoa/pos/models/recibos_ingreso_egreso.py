"""
Consecutivos y recibos de ingreso / egreso POS por bodega.
"""

from decimal import Decimal
from typing import List

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.mixins import CampoDescripcionTipoImportar, CreateUpdateMixin
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.forma_pago import FormaDePago


def _obtener_y_incrementar_consecutivo(
    modelo_consecutivo, bodega_id: int, numero_solicitado: int | None = None
):
    """
    Incrementa el consecutivo por bodega bajo bloqueo (select_for_update)
    y retorna el siguiente número.

    Si se indica numero_solicitado, reserva ese número y avanza el contador
    solo si es mayor al último usado.
    """
    consecutivo, _ = modelo_consecutivo.objects.select_for_update().get_or_create(
        bodega_id=bodega_id,
        defaults={"consecutivo": 0},
    )
    if numero_solicitado is not None:
        n = int(numero_solicitado)
        if n < 1:
            raise ValueError("numero_solicitado must be >= 1")
        if n > int(consecutivo.consecutivo):
            consecutivo.consecutivo = n
            consecutivo.save(update_fields=["consecutivo", "updated_at"])
        return n

    siguiente = consecutivo.consecutivo + 1
    consecutivo.consecutivo = siguiente
    consecutivo.save(update_fields=["consecutivo", "updated_at"])
    return siguiente


def _peek_siguiente_consecutivo(modelo_consecutivo, bodega_id: int) -> int:
    """Siguiente número sin incrementar (informativo para el alta)."""
    fila = (
        modelo_consecutivo.objects.filter(bodega_id=bodega_id)
        .only("consecutivo")
        .first()
    )
    return int(fila.consecutivo) + 1 if fila is not None else 1


def _decrementar_consecutivo_si_ultimo(
    modelo_consecutivo,
    bodega_id: int,
    numero_recibo_eliminado: int,
) -> bool:
    """
    Decrementa el consecutivo en 1 únicamente cuando el recibo eliminado
    corresponde al último número emitido de la bodega.
    """
    consecutivo = (
        modelo_consecutivo.objects.select_for_update()
        .filter(bodega_id=bodega_id)
        .first()
    )
    if not consecutivo:
        return False
    if consecutivo.consecutivo != numero_recibo_eliminado:
        return False
    if consecutivo.consecutivo <= 0:
        return False
    consecutivo.consecutivo = consecutivo.consecutivo - 1
    consecutivo.save(update_fields=["consecutivo", "updated_at"])
    return True


@auditlog.register()
class PosConsecutivoReciboIngreso(models.Model):
    """Un consecutivo por bodega para recibos de ingreso."""

    bodega = models.OneToOneField(
        to=Bodega,
        on_delete=models.CASCADE,
        related_name="pos_consecutivo_recibo_ingreso",
        verbose_name=_("bodega"),
    )
    consecutivo = models.IntegerField(
        _("consecutivo"),
        default=0,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "pos"
        db_table = "pos_consecutivo_recibo_ingreso"
        verbose_name = _("consecutivo recibo ingreso POS")
        verbose_name_plural = _("consecutivos recibo ingreso POS")
        ordering = ("bodega_id",)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="bodega_id", titulo="Bodega", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="consecutivo", titulo="Consecutivo", ancho_porcentaje=20
            ),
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

    def __str__(self) -> str:
        bid = getattr(self, "bodega_id", None)
        return f"Ingreso bodega {bid}: {self.consecutivo}"

    @classmethod
    def tomar_siguiente_consecutivo(
        cls, bodega_id: int, numero_solicitado: int | None = None
    ):
        return _obtener_y_incrementar_consecutivo(
            cls, bodega_id, numero_solicitado=numero_solicitado
        )

    @classmethod
    def peek_siguiente_consecutivo(cls, bodega_id: int) -> int:
        return _peek_siguiente_consecutivo(cls, bodega_id)

    @classmethod
    def decrementar_si_ultimo(
        cls, bodega_id: int, numero_recibo_eliminado: int
    ) -> bool:
        return _decrementar_consecutivo_si_ultimo(
            cls,
            bodega_id=bodega_id,
            numero_recibo_eliminado=numero_recibo_eliminado,
        )


@auditlog.register()
class PosConsecutivoReciboEgreso(models.Model):
    """Un consecutivo por bodega para recibos de egreso."""

    bodega = models.OneToOneField(
        to=Bodega,
        on_delete=models.CASCADE,
        related_name="pos_consecutivo_recibo_egreso",
        verbose_name=_("bodega"),
    )
    consecutivo = models.IntegerField(
        _("consecutivo"),
        default=0,
        validators=[MinValueValidator(0)],
    )
    created_at = models.DateTimeField(_("creado en"), auto_now_add=True)
    updated_at = models.DateTimeField(_("actualizado en"), auto_now=True)

    class Meta:
        app_label = "pos"
        db_table = "pos_consecutivo_recibo_egreso"
        verbose_name = _("consecutivo recibo egreso POS")
        verbose_name_plural = _("consecutivos recibo egreso POS")
        ordering = ("bodega_id",)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="bodega_id", titulo="Bodega", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="consecutivo", titulo="Consecutivo", ancho_porcentaje=20
            ),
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

    def __str__(self) -> str:
        bid = getattr(self, "bodega_id", None)
        return f"Egreso bodega {bid}: {self.consecutivo}"

    @classmethod
    def tomar_siguiente_consecutivo(
        cls, bodega_id: int, numero_solicitado: int | None = None
    ):
        return _obtener_y_incrementar_consecutivo(
            cls, bodega_id, numero_solicitado=numero_solicitado
        )

    @classmethod
    def peek_siguiente_consecutivo(cls, bodega_id: int) -> int:
        return _peek_siguiente_consecutivo(cls, bodega_id)

    @classmethod
    def decrementar_si_ultimo(
        cls, bodega_id: int, numero_recibo_eliminado: int
    ) -> bool:
        return _decrementar_consecutivo_si_ultimo(
            cls,
            bodega_id=bodega_id,
            numero_recibo_eliminado=numero_recibo_eliminado,
        )


class EstadoInterfazContabilidadChoices(models.IntegerChoices):
    """Estado de interfaz del recibo POS con contabilidad (HU-CTB-002 F6)."""

    SIN_INTERFAZAR = 0, _("Sin interfazar")
    INTERFAZADO = 1, _("Interfazado")
    PENDIENTE_CONTABILIDAD = 2, _("Pendiente contabilidad")
    EN_PROCESO = 5, _("En proceso interfaz")


class PosReciboIngresoBase(CreateUpdateMixin):
    """Campos comunes a recibo ingreso y egreso."""

    bodega = models.ForeignKey(
        to=Bodega,
        on_delete=models.RESTRICT,
        related_name="%(class)s_set",
        verbose_name=_("bodega"),
    )
    numero = models.PositiveIntegerField(
        _("número"),
        validators=[MinValueValidator(1)],
    )
    fecha = models.DateField(_("fecha"))
    tercero = models.ForeignKey(
        to=Tercero,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="%(class)s_set",
        verbose_name=_("tercero"),
    )
    vendedor = models.ForeignKey(
        to=Vendedores,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="%(class)s_set",
        verbose_name=_("vendedor"),
    )
    forma_de_pago = models.ForeignKey(
        to=FormaDePago,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="%(class)s_set",
        verbose_name=_("forma de pago"),
    )
    anulado = models.BooleanField(_("anulado"), default=False)
    valor = models.DecimalField(
        _("valor"),
        max_digits=20,
        decimal_places=4,
        default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    usuario = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,
        related_name="%(class)s_set",
        verbose_name=_("usuario"),
    )
    observaciones = models.TextField(_("observaciones"), blank=True, default="")
    estado_interfaz_contabilidad = models.PositiveSmallIntegerField(
        _("estado interfaz contabilidad"),
        choices=EstadoInterfazContabilidadChoices.choices,
        default=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
    )

    class Meta:
        abstract = True

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="bodega.descripcion",
                titulo="Bodega",
            ),
            ExportarColumnaProp(
                llave="numero",
                titulo="Número",
            ),
            ExportarColumnaProp(llave="fecha", titulo="Fecha", es_fecha=True),
            ExportarColumnaProp(
                llave="tercero.identificacion",
                titulo="Tercero",
            ),
            ExportarColumnaProp(
                llave="vendedor.identificacion",
                titulo="Vendedor",
            ),
            ExportarColumnaProp(
                llave="forma_de_pago.descripcion",
                titulo="Forma de pago",
            ),
            ExportarColumnaProp(llave="anulado", titulo="Anulado"),
            ExportarColumnaProp(
                llave="valor",
                titulo="Valor",
                es_numero_formateado=True,
                cantidad_decimales=4,
            ),
            ExportarColumnaProp(
                llave="observaciones",
                titulo="Observaciones",
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(llave="bodega", titulo="Bodega", tipo=int),
            CampoDescripcionTipoImportar(llave="numero", titulo="Número", tipo=int),
            CampoDescripcionTipoImportar(llave="fecha", titulo="Fecha", tipo=str),
            CampoDescripcionTipoImportar(llave="tercero", titulo="Tercero", tipo=int),
            CampoDescripcionTipoImportar(llave="vendedor", titulo="Vendedor", tipo=int),
            CampoDescripcionTipoImportar(
                llave="forma_de_pago", titulo="Forma de pago", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="anulado", titulo="Anulado", tipo=bool),
            CampoDescripcionTipoImportar(llave="valor", titulo="Valor", tipo=float),
            CampoDescripcionTipoImportar(llave="usuario", titulo="Usuario", tipo=int),
            CampoDescripcionTipoImportar(
                llave="observaciones", titulo="Observaciones", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="activo", titulo="Activo", tipo=bool),
        ]


@auditlog.register()
class PosReciboIngreso(PosReciboIngresoBase):
    """Recibo de ingreso POS."""

    class Meta:
        app_label = "pos"
        db_table = "pos_recibo_ingreso"
        verbose_name = _("recibo ingreso POS")
        verbose_name_plural = _("recibos ingreso POS")
        ordering = ("-fecha", "-numero")
        constraints = [
            models.UniqueConstraint(
                fields=["bodega", "numero"],
                name="pos_recibo_ingreso_bodega_numero_uniq",
            ),
        ]

    def __str__(self) -> str:
        bid = getattr(self, "bodega_id", None)
        return f"Ingreso {bid}-{self.numero}"


@auditlog.register()
class PosReciboEgreso(PosReciboIngresoBase):
    """Recibo de egreso POS."""

    class Meta:
        app_label = "pos"
        db_table = "pos_recibo_egreso"
        verbose_name = _("recibo egreso POS")
        verbose_name_plural = _("recibos egreso POS")
        ordering = ("-fecha", "-numero")
        constraints = [
            models.UniqueConstraint(
                fields=["bodega", "numero"],
                name="pos_recibo_egreso_bodega_numero_uniq",
            ),
        ]

    def __str__(self) -> str:
        bid = getattr(self, "bodega_id", None)
        return f"Egreso {bid}-{self.numero}"
