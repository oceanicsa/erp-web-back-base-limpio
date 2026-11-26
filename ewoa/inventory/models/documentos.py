from datetime import datetime
from typing import List

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Ciudad
from ewoa.common.models.tercero import (
    Tercero,
    TerceroContrato,
    TerceroDireccionDespacho,
)
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CreateUpdateMixin,
    crear_campo_importar_con_choices,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.constants.concepto_compra_constants import ConceptoCompraChoices
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tasa_impuestos import (
    DianMotivosNotasDC,
    DianTarifaInc,
    DianTarifaIva,
    DianTiposOperaciones,
)
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices, TipoDocumento
from ewoa.users.models import User

LBL_BODEGA_DESTINO = "Bodega destino"
LBL_COSTO_TOTAL = "Costo total"
LBL_COSTO_UNITARIO = "Costo unitario"
LBL_DESC_PCT = "Descuento porcentaje"
LBL_DESC_VALOR = "Descuento valor"
LBL_DIR_DESPACHO = "Dirección despacho"
LBL_ESTADO_CONTAB = "Estado interfaz contabilidad"
LBL_ESTADO_CXC = "Estado interfaz CxC"
LBL_FECHA_ACTUALIZACION = "Fecha actualización"
LBL_FECHA_CREACION = "Fecha creación"
LBL_NUM_DOCUMENTO = "Número de documento"
LBL_NUM_ITEM = "Número de item"
LBL_PRECIO_TOTAL = "Precio total"
LBL_PRECIO_UNITARIO = "Precio unitario"
LBL_SIN_INTERFAZAR = "Sin interfazar"
LBL_TIPO_DOCUMENTO = "Tipo de documento"
LBL_TOT_BASE = "Tot base"
LBL_TOT_DESC = "Tot descuento"
LBL_TOT_GRAN = "Tot gran total"
LBL_TOT_VALOR = "Tot valor total"
LBL_TRASLADO_TOTAL = "Traslado costo total"
LBL_TRASLADO_UNIT = "Traslado costo unitario"
LLAVE_BODEGA_DESC = "bodega.descripcion"
LLAVE_DOC_NUMERO = "documento.numero_documento"
LLAVE_DOC_PREFIJO = "documento.prefijo"
LLAVE_DOC_TIPO_CODIGO = "documento.tipo_de_documento.codigo"
LLAVE_PRODUCTO_DESC = "producto.descripcion"
LLAVE_USUARIO = "usuario.username"


class EstadoEdicionChoices(models.IntegerChoices):
    EN_EDICION = 0, "En edicion"
    EDICION_CERRADA = 1, "Edicion cerrada"


class ModoDetalleDocumentoChoices(models.IntegerChoices):
    """
    HU-02: indicador interno PRODUCTO | GASTO (no mezcla líneas).
    """

    PRODUCTO = 1, "Producto"
    GASTO = 2, "Gasto"


class OrigenChoices(models.IntegerChoices):
    NA = 0, "NA"
    DIGITADO = 1, "Digitado"
    DUPLICADO = 2, "Duplicado"
    IMPORTADO = 3, "Importado"
    QR = 4, "QR"
    EXPLOSION_KIT = 5, "Explosion Kit"
    EMAIL = 6, "Recibida por correo"
    TIENDA_VIRTUAL = 7, "Venta virtual"


class ClasificacionCompraEstadoChoices(models.IntegerChoices):
    SIN_CLASIFICAR = 0, _("Sin clasificar")
    PROPUESTA = 1, _("Propuesta")
    CONFIRMADA = 2, _("Confirmada")


class EstadoProcesamientoItemChoices(models.IntegerChoices):
    """
    Estado de procesamiento de un ítem origen al generar documentos destino.
    """

    PENDIENTE = 0, "Pendiente"
    PARCIAL = 1, "Parcial"
    COMPLETO = 2, "Completo"


class EstadoEnvioChoices(models.IntegerChoices):
    SIN_ENVIAR = 0, "Sin enviar"
    ENVIANDO = 1, "Enviando"
    ENVIADO = 2, "Enviado"
    ERROR = 9, "Error"


class EstadoAcuseChoices(models.IntegerChoices):
    NO_REALIZADO = 0, "Acuse no realizado"
    REALIZADO = 1, "Acuse realizado"


class EstadoRespuestaAcuseChoices(models.IntegerChoices):
    ESPERANDO = 0, "A la espera"
    ACEPTADA = 1, "Aceptada"
    RECHAZADA = 2, "Rechazada"
    EN_VERIFICACION = 3, "En verificación"


class ContingenciaTipoDocChoices(models.IntegerChoices):
    NO = 0, "No"
    CONTINGENCIA = 1, "Contingencia"
    PAPEL = 2, "Papel"
    COMPUTADOR = 3, "Computador"


class EstadoPagoChoices(models.IntegerChoices):
    SIN_PAGAR = 0, "Sin pagar"
    PAGADO = 1, "Pagado"


class EstadoSeparadoChoices(models.IntegerChoices):
    """Solo aplica a documentos de clase Separado."""

    ACTIVO = 1, "Activo"
    COMPLETADO = 2, "Completado"
    FACTURADO = 3, "Facturado"
    CANCELADO = 4, "Cancelado"
    VENCIDO = 5, "Vencido"


class EstadoInterfazCxcChoices(models.IntegerChoices):
    """
    Estado de interfaz del documento con cuentas por cobrar (CxC).
    """

    SIN_INTERFAZAR = 0, _(LBL_SIN_INTERFAZAR)
    INTERFAZADO = 1, _("Interfazado")


class EstadoInterfazCxpChoices(models.IntegerChoices):
    """
    Estado de interfaz del documento con cuentas por pagar (CxP).
    """

    SIN_INTERFAZAR = 0, _(LBL_SIN_INTERFAZAR)
    INTERFAZADO = 1, _("Interfazado")


class EstadoInterfazContabilidadChoices(models.IntegerChoices):
    """
    Estado de interfaz del documento con contabilidad (HU-CTB-002).
    """

    SIN_INTERFAZAR = 0, _(LBL_SIN_INTERFAZAR)
    INTERFAZADO = 1, _("Interfazado")
    PENDIENTE_CONTABILIDAD = 2, _("Pendiente contabilidad")
    EN_PROCESO = 5, _("En proceso interfaz")


class DocumentoDatoTipoChoices(models.IntegerChoices):
    """
    Tipos de datos que se pueden almacenar en DocumentoDato.
    """

    TRM = 1, "TRM"  # Tasa Representativa del Mercado


class KdsEstadoItemsDocumentoChoices(models.IntegerChoices):
    """
    Estado agregado de ítems del documento en KDS.
    """

    PENDIENTE = 0, _("Pendiente")
    EN_PROCESO = 1, _("En proceso")
    LISTOS = 2, _("Listos")


class KdsModoServicioChoices(models.IntegerChoices):
    """
    Modo de servicio asociado al pedido KDS.
    """

    MESA = 0, _("Mesa")
    PARA_LLEVAR = 1, _("Para llevar")
    DOMICILIO = 2, _("Domicilio")


def _documento_cabecera_str(documento, sufijo: str = "") -> str:
    codigo = documento.tipo_de_documento.codigo
    base = f"{codigo} - {documento.prefijo} - {documento.numero_documento}"
    return f"{base} - {sufijo}" if sufijo else base


@auditlog.register()
class Documento(CreateUpdateMixin):
    anio = models.IntegerField(null=True, blank=True)
    mes = models.IntegerField(null=True, blank=True)
    tipo_de_documento = models.ForeignKey(
        TipoDocumento,
        on_delete=models.RESTRICT,
        null=False,
        blank=False,
        related_name="tipo_documentos",
    )

    prefijo = models.CharField(max_length=5, null=False, blank=False)

    numero_documento = models.IntegerField(null=False, blank=False)
    fecha = models.DateField(null=False, blank=False)
    fecha_cierre = models.DateField(null=True, blank=True, db_index=True)
    documento_externo = models.CharField(max_length=50, null=True, blank=True)
    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="terceros_documentos",
    )
    direccion_despacho = models.ForeignKey(
        TerceroDireccionDespacho,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direcciones_despacho_documentos",
    )
    despacho_direccion = models.CharField(max_length=150, null=True, blank=True)
    despacho_ciudad = models.ForeignKey(
        Ciudad,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="ciudades_despacho_documentos",
    )
    forma_de_pago = models.ForeignKey(
        FormaDePago,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="formas_de_pago_documentos",
    )
    vendedor = models.ForeignKey(
        Vendedores,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="vendedores_documentos",
    )
    operador_crediticio = models.ForeignKey(
        Tercero,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="documentos_operador_crediticio",
        verbose_name=_("operador crediticio"),
    )
    mesa = models.ForeignKey(
        "pos.PosSeccionMesa",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mesas_documentos",
    )
    estado_edicion = models.IntegerField(
        null=False,
        blank=False,
        choices=EstadoEdicionChoices.choices,
        default=EstadoEdicionChoices.EN_EDICION,
    )
    modo_detalle = models.SmallIntegerField(
        _("modo detalle"),
        choices=ModoDetalleDocumentoChoices.choices,
        null=False,
        blank=False,
        default=ModoDetalleDocumentoChoices.PRODUCTO,
        db_index=True,
        help_text=_(
            "HU-02: PRODUCTO o GASTO. Interno para motor contable e informes; "
            "inmutable una vez contabilizado (RN-06)."
        ),
    )
    anulado = models.BooleanField(null=False, blank=False, default=False)
    precuenta_generada = models.BooleanField(
        null=False,
        blank=False,
        default=False,
        help_text="Indica si la precuenta (tirilla POS) fue generada/impresa.",
    )
    qr_pending_review = models.BooleanField(
        _("pedido QR pendiente de revisión"),
        default=False,
        help_text=(
            "True cuando el cliente confirmó un pedido QR y el operador "
            "aún no comanda."
        ),
    )
    qr_awaiting_payment = models.BooleanField(
        _("pedido QR pendiente de pago"),
        default=False,
        db_index=True,
        help_text=(
            "True mientras el pago obligatorio por QR no está confirmado; "
            "no debe mostrarse en Touch (HU-01/HU-03)."
        ),
    )
    qr_pagado = models.BooleanField(
        _("pedido QR pagado (Wompi)"),
        default=False,
        db_index=True,
        help_text=(
            "True cuando Wompi confirmó el pago del pedido QR. "
            "La mesa sigue abierta; el Touch solo refleja (HU-03/HU-04). "
            "No equivale a estado_pago=PAGADO del cierre de caja."
        ),
    )
    qr_last_order_at = models.DateTimeField(
        _("último pedido QR"),
        null=True,
        blank=True,
    )
    requiere_revision_correo = models.BooleanField(
        _("requiere revisión por correo"),
        default=False,
        help_text=_(
            "True cuando la factura llegó por correo pero la lectura IA falló "
            "o quedó incompleta."
        ),
    )
    clasificacion_compra_estado = models.SmallIntegerField(
        _("estado clasificación compra"),
        choices=ClasificacionCompraEstadoChoices.choices,
        default=ClasificacionCompraEstadoChoices.SIN_CLASIFICAR,
        null=False,
        blank=False,
    )
    correo_message_id = models.CharField(
        _("Message-ID correo origen"),
        max_length=512,
        null=True,
        blank=True,
        db_index=True,
    )
    origen = models.SmallIntegerField(
        choices=OrigenChoices.choices,
        null=True,
        blank=True,
        default=OrigenChoices.NA,
    )
    numero_grupo_importacion = models.PositiveIntegerField(
        _("número de grupo (importación Excel)"),
        null=True,
        blank=True,
        help_text=_(
            "Valor de la columna NUMERO del Excel al importar movimientos; "
            "no es el consecutivo del documento."
        ),
    )
    facturacion_qr_public_token = models.CharField(
        _("token público tienda virtual"),
        max_length=128,
        null=True,
        blank=True,
        db_index=True,
        help_text=_(
            "Token del enlace público al crear el pedido tienda virtual. "
            "Uso interno de autorización; no mostrar al usuario final."
        ),
    )
    orden_de_compra = models.CharField(max_length=50, null=True, blank=True)
    observaciones = models.TextField(null=True, blank=True)
    cantidad_de_bolsas = models.PositiveSmallIntegerField(
        null=True, blank=True, default=0
    )
    valor_unitario_bolsa = models.PositiveSmallIntegerField(
        null=True, blank=True, default=0
    )
    valor_total_bolsas = models.DecimalField(
        max_digits=9, decimal_places=0, null=True, blank=True, default=0
    )
    # Domicilio (flujo tipo bolsas: monto suma a tot_gran_total)
    domicilio_activo = models.BooleanField(
        _("domicilio activo"),
        default=False,
        null=False,
        blank=False,
    )
    domicilio_nombre = models.CharField(
        _("domicilio nombre"), max_length=250, null=True, blank=True
    )
    domicilio_telefono = models.CharField(
        _("domicilio teléfono"), max_length=100, null=True, blank=True
    )
    domicilio_direccion = models.TextField(
        _("domicilio dirección"), null=True, blank=True
    )
    domicilio_observacion = models.TextField(
        _("domicilio observación"), null=True, blank=True
    )
    domicilio_monto = models.DecimalField(
        _("domicilio monto"),
        max_digits=20,
        decimal_places=6,
        null=False,
        blank=False,
        default=0,
    )
    domiciliario = models.ForeignKey(
        "common.Domiciliario",
        on_delete=models.SET_NULL,
        related_name="documentos_domicilio",
        null=True,
        blank=True,
        verbose_name=_("domiciliario"),
    )
    valor_flete = models.DecimalField(
        _("valor flete"),
        max_digits=20,
        decimal_places=6,
        null=False,
        blank=False,
        default=0,
        help_text=_(
            "Cargo de flete en cabecera (mismo modelo que bolsas: "
            "suma a tot_gran_total)."
        ),
    )
    tot_descuento = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_iva = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_inc = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_ibua = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_icui = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_licor = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_cigarrillo = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_gran_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_retefuente = models.DecimalField(
        _("total valor retefuente"),
        max_digits=20,
        decimal_places=6,
        null=False,
        blank=False,
        default=0,
    )
    tot_valor_reteica = models.DecimalField(
        _("total valor reteICA"),
        max_digits=20,
        decimal_places=6,
        null=False,
        blank=False,
        default=0,
    )
    retencion_manual = models.BooleanField(
        _("retención manual"),
        default=False,
        help_text=_(
            "Si es True, el orquestador no recalcula ni sobrescribe "
            "tot_valor_retefuente / tot_valor_reteica."
        ),
    )
    tipo_operacion = models.SmallIntegerField(
        _("tipo de operación"),
        choices=[
            (c.value, c.label)
            for c in ConceptoCompraChoices
            if c.value != ConceptoCompraChoices.NINGUNO
        ],
        null=True,
        blank=True,
        help_text=_(
            "Tipo de operación para retenciones "
            "(compras, servicios, honorarios, arrendamiento)."
        ),
    )
    usuario = models.ForeignKey(
        to=User,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="usuarios_documentos",
    )
    estado_pago = models.SmallIntegerField(
        choices=EstadoPagoChoices.choices,
        null=False,
        blank=False,
        default=EstadoPagoChoices.SIN_PAGAR,
    )
    estado_separado = models.SmallIntegerField(
        choices=EstadoSeparadoChoices.choices,
        null=True,
        blank=True,
        help_text=_("Estado del separado; solo para clase Separado."),
    )
    fecha_limite_separado = models.DateField(
        null=True,
        blank=True,
        help_text=_("Fecha límite de pago del separado."),
    )
    documento_factura_separado = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="separados_facturados_desde_este",
        help_text=_("Factura de venta generada al cerrar el separado."),
    )
    estado_interfaz_cxc = models.SmallIntegerField(
        _(LBL_ESTADO_CXC),
        choices=EstadoInterfazCxcChoices.choices,
        null=False,
        blank=False,
        default=EstadoInterfazCxcChoices.SIN_INTERFAZAR,
    )
    estado_interfaz_cxp = models.SmallIntegerField(
        _("Estado interfaz CxP"),
        choices=EstadoInterfazCxpChoices.choices,
        null=False,
        blank=False,
        default=EstadoInterfazCxpChoices.SIN_INTERFAZAR,
    )
    estado_interfaz_contabilidad = models.SmallIntegerField(
        _(LBL_ESTADO_CONTAB),
        choices=EstadoInterfazContabilidadChoices.choices,
        null=False,
        blank=False,
        default=EstadoInterfazContabilidadChoices.SIN_INTERFAZAR,
    )
    contrato = models.ForeignKey(
        TerceroContrato,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="documentos",
        verbose_name=_("contrato"),
    )
    factura_origen = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_factura_origen",
        verbose_name=_("factura origen"),
    )
    documento_consumo_kit = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_origen_kit",
        verbose_name=_("documento consumo kit"),
    )
    documento_origen = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_consumo_kit",
        verbose_name=_("documento origen"),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = "documento"
        verbose_name_plural = "documentos"
        ordering = ["-fecha"]
        unique_together = ["tipo_de_documento", "prefijo", "numero_documento"]
        db_table = "inm_documento"
        indexes = [
            models.Index(fields=["tipo_de_documento", "prefijo", "numero_documento"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["correo_message_id"],
                condition=models.Q(correo_message_id__isnull=False),
                name="uniq_inm_documento_correo_message_id",
            ),
            models.UniqueConstraint(
                fields=[
                    "tipo_de_documento",
                    "prefijo",
                    "numero_grupo_importacion",
                ],
                condition=models.Q(
                    origen=OrigenChoices.IMPORTADO,
                    numero_grupo_importacion__isnull=False,
                    anulado=False,
                ),
                name="uniq_inm_doc_import_grupo_prefijo_tipo",
            ),
        ]

    def __str__(self):
        return _documento_cabecera_str(self)

    def __repr__(self):
        codigo = self.tipo_de_documento.codigo
        return (
            f"Documento(id={self.id}, tipo_de_documento={codigo}, "
            f"prefijo={self.prefijo}, numero_documento={self.numero_documento})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    def en_estado_edicion(self) -> bool:
        """
        Verifica si el documento está en estado de edición.
        """
        return self.estado_edicion == EstadoEdicionChoices.EN_EDICION

    def esta_anulado(self) -> bool:
        """
        Verifica si el documento está anulado.
        """
        return self.anulado

    def es_editable(self) -> bool:
        """
        Verifica si el documento es editable (en edición y no anulado).
        """
        return self.en_estado_edicion() and not self.esta_anulado()

    @property
    def es_detalle_gasto(self) -> bool:
        """True si el detalle del documento es de gastos (no productos).

        Usado por el motor contable y por validaciones de mezcla (RN-05/RN-06).
        """
        return int(self.modo_detalle or 0) == ModoDetalleDocumentoChoices.GASTO

    @property
    def es_detalle_producto(self) -> bool:
        """
        True si el detalle del documento es de productos/inventario.
        """
        return int(self.modo_detalle or 0) == ModoDetalleDocumentoChoices.PRODUCTO

    # TODO(activos-fijos): cuando exista modo_detalle ACTIVO_FIJO (u otro indicador
    # estable en Documento), añadir ``es_detalle_activo_fijo`` análogo a gasto/producto.

    def es_documento_electronico(self) -> bool:
        """
        Verifica si el documento requiere registro electrónico.
        """
        return self.tipo_de_documento.es_documento_electronico

    def es_pagado(self) -> bool:
        """
        Verifica si el documento está pagado.
        """
        return self.estado_pago == EstadoPagoChoices.PAGADO

    def es_sin_pagar(self) -> bool:
        """
        Verifica si el documento está sin pagar.
        """
        return self.estado_pago == EstadoPagoChoices.SIN_PAGAR

    def forma_pago_requiere_pago_multiple(self) -> bool:
        """
        Verifica si la forma de pago requiere pago múltiple.
        """
        return (
            self.tipo_de_documento.cab_req_forma_pago
            == CabReqFormaPagoChoices.SI_MULTIPLE
        )

    def es_no_pagada_para_informe_pos(self) -> bool:
        """
        Regla POS: documento "no pagado" solo cuando exige pago multiple y su estado de
        pago está en SIN_PAGAR.
        """
        return self.forma_pago_requiere_pago_multiple() and self.es_sin_pagar()

    def es_nota_credito_factura_venta(self) -> bool:
        """
        Verifica si el documento es una nota de crédito de factura de venta.
        """
        return self.tipo_de_documento.es_nota_credito_factura_venta

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="tipo_de_documento.codigo", titulo=LBL_TIPO_DOCUMENTO
            ),
            ExportarColumnaProp(llave="prefijo", titulo="Prefijo"),
            ExportarColumnaProp(llave="numero_documento", titulo=LBL_NUM_DOCUMENTO),
            ExportarColumnaProp(llave="fecha", titulo="Fecha", es_fecha=True),
            ExportarColumnaProp(llave="documento_externo", titulo="Documento externo"),
            ExportarColumnaProp(llave="tercero.nombre", titulo="Tercero"),
            ExportarColumnaProp(
                llave="direccion_despacho.direccion", titulo=LBL_DIR_DESPACHO
            ),
            ExportarColumnaProp(llave="despacho_direccion", titulo=LBL_DIR_DESPACHO),
            ExportarColumnaProp(
                llave="despacho_ciudad.descripcion", titulo="Ciudad despacho"
            ),
            ExportarColumnaProp(
                llave="forma_de_pago.descripcion", titulo="Forma de pago"
            ),
            ExportarColumnaProp(llave="vendedor.nombre", titulo="Vendedor"),
            ExportarColumnaProp(llave="estado_edicion", titulo="Estado edición"),
            ExportarColumnaProp(llave="anulado", titulo="Anulado"),
            ExportarColumnaProp(llave="origen", titulo="Origen"),
            ExportarColumnaProp(llave="orden_de_compra", titulo="Orden de compra"),
            ExportarColumnaProp(llave="observaciones", titulo="Observaciones"),
            ExportarColumnaProp(llave=LLAVE_USUARIO, titulo="Usuario"),
            ExportarColumnaProp(llave="estado_pago", titulo="Estado pago"),
            ExportarColumnaProp(llave="estado_interfaz_cxc", titulo=LBL_ESTADO_CXC),
            ExportarColumnaProp(
                llave="estado_interfaz_contabilidad",
                titulo=LBL_ESTADO_CONTAB,
            ),
            ExportarColumnaProp(
                llave="created_at", titulo=LBL_FECHA_CREACION, es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo=LBL_FECHA_ACTUALIZACION, es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_de_documento_codigo", titulo=LBL_TIPO_DOCUMENTO
            ),
            CampoDescripcionTipoImportar(llave="prefijo", titulo="Prefijo"),
            CampoDescripcionTipoImportar(
                llave="numero_documento", titulo=LBL_NUM_DOCUMENTO
            ),
            CampoDescripcionTipoImportar(llave="fecha", titulo="Fecha", tipo=str),
            CampoDescripcionTipoImportar(
                llave="documento_externo", titulo="Documento externo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="tercero_identificacion", titulo="Tercero", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="direccion_despacho_direccion",
                titulo=LBL_DIR_DESPACHO,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="despacho_direccion", titulo=LBL_DIR_DESPACHO, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="despacho_ciudad_descripcion", titulo="Ciudad despacho", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="forma_de_pago_codigo", titulo="Forma de pago", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="vendedor_nombre", titulo="Vendedor", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="estado_edicion", titulo="Estado edición", tipo=int
            ),
            CampoDescripcionTipoImportar(llave="anulado", titulo="Anulado", tipo=bool),
            CampoDescripcionTipoImportar(llave="origen", titulo="Origen", tipo=int),
            CampoDescripcionTipoImportar(
                llave="orden_de_compra", titulo="Orden de compra", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="observaciones", titulo="Observaciones", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="usuario_username", titulo="Usuario", tipo=str
            ),
            crear_campo_importar_con_choices(
                llave="estado_interfaz_cxc",
                titulo=LBL_ESTADO_CXC,
                tipo=int,
                choices_class=EstadoInterfazCxcChoices,
            ),
            crear_campo_importar_con_choices(
                llave="estado_interfaz_contabilidad",
                titulo=LBL_ESTADO_CONTAB,
                tipo=int,
                choices_class=EstadoInterfazContabilidadChoices,
            ),
        ]

    def save(self, *args, **kwargs):
        if self.fecha:
            self.anio = self.fecha.year
            self.mes = self.fecha.month
            if not self.fecha_cierre:
                self.fecha_cierre = self.fecha
        super().save(*args, **kwargs)


@auditlog.register()
class DocumentoImpresion(models.Model):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_impresiones",
    )
    impreso = models.DateTimeField(null=True, blank=True, auto_now_add=True)
    usuario = models.CharField(max_length=100, null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = "documento impresion"
        verbose_name_plural = "documentos impresiones"
        ordering = ["-impreso"]
        db_table = "inm_documento_impresion"
        indexes = [
            models.Index(fields=["documento"]),
        ]

    def __str__(self):
        return _documento_cabecera_str(self.documento)

    def __repr__(self):
        doc = self.documento
        codigo = doc.tipo_de_documento.codigo
        return (
            f"DocumentoImpresion(id={self.id}, documento={codigo} - "
            f"{doc.prefijo} - {doc.numero_documento}, impreso={self.impreso}, "
            f"usuario={self.usuario})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave=LLAVE_DOC_TIPO_CODIGO, titulo=LBL_TIPO_DOCUMENTO),
            ExportarColumnaProp(llave=LLAVE_DOC_PREFIJO, titulo="Prefijo"),
            ExportarColumnaProp(llave=LLAVE_DOC_NUMERO, titulo=LBL_NUM_DOCUMENTO),
            ExportarColumnaProp(llave="impreso", titulo="Impreso", es_fecha=True),
            ExportarColumnaProp(llave="usuario", titulo="Usuario"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="documento_tipo_de_documento_codigo",
                titulo=LBL_TIPO_DOCUMENTO,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="documento_prefijo", titulo="Prefijo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="documento_numero_documento",
                titulo=LBL_NUM_DOCUMENTO,
                tipo=int,
            ),
            CampoDescripcionTipoImportar(llave="impreso", titulo="Impreso", tipo=str),
            CampoDescripcionTipoImportar(llave="usuario", titulo="Usuario", tipo=str),
        ]


@auditlog.register()
class DocumentoKds(CreateUpdateMixin):
    """Metadatos KDS a nivel de documento (pedido).

    Un registro por documento.
    """

    documento = models.OneToOneField(
        Documento,
        on_delete=models.CASCADE,
        related_name="documento_kds",
        verbose_name=_("documento"),
    )
    kds_estado_items = models.SmallIntegerField(
        choices=KdsEstadoItemsDocumentoChoices.choices,
        default=KdsEstadoItemsDocumentoChoices.PENDIENTE,
        verbose_name=_("estado ítems KDS"),
    )
    kds_pedido_completado = models.BooleanField(
        default=False,
        verbose_name=_("pedido KDS completado"),
    )
    hora_completada = models.DateTimeField(
        _("hora completada"),
        null=True,
        blank=True,
    )
    kds_modo_servicio = models.SmallIntegerField(
        choices=KdsModoServicioChoices.choices,
        default=KdsModoServicioChoices.MESA,
        verbose_name=_("modo de servicio KDS"),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("documento KDS")
        verbose_name_plural = _("documentos KDS")
        db_table = "inm_documento_kds"
        indexes = [
            models.Index(fields=["documento"]),
        ]

    def __str__(self) -> str:
        return f"KDS doc {self.documento_id}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="documento_id", titulo="Documento", ancho_porcentaje=18
            ),
            ExportarColumnaProp(
                llave="kds_estado_items",
                titulo="Estado ítems KDS",
                ancho_porcentaje=16,
            ),
            ExportarColumnaProp(
                llave="kds_pedido_completado",
                titulo="Pedido completado",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(
                llave="hora_completada",
                titulo="Hora completada",
                ancho_porcentaje=14,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="kds_modo_servicio",
                titulo="Modo servicio",
                ancho_porcentaje=14,
            ),
            ExportarColumnaProp(llave="activo", titulo="Activo", ancho_porcentaje=10),
            ExportarColumnaProp(
                llave="created_at",
                titulo="Creado",
                ancho_porcentaje=14,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo="Actualizado",
                ancho_porcentaje=14,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="documento_id", titulo="Documento", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="kds_estado_items", titulo="Estado ítems KDS", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="kds_pedido_completado",
                titulo="Pedido completado",
                tipo=bool,
            ),
            CampoDescripcionTipoImportar(
                llave="hora_completada",
                titulo="Hora completada",
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave="kds_modo_servicio", titulo="Modo servicio", tipo=int
            ),
        ]


@auditlog.register()
class DocumentoItem(CreateUpdateMixin):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_items",
    )
    numero_item = models.PositiveSmallIntegerField(null=False, blank=False)
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        null=False,
        blank=False,
        related_name="bodegas_documentos_items",
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.RESTRICT,
        null=False,
        blank=False,
        related_name="productos_documentos_items",
    )
    centro_costo = models.ForeignKey(
        CentroDeCosto,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="centros_costo_documentos_items",
    )
    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="terceros_documentos_items",
    )
    cantidad = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    costo_unitario = models.DecimalField(
        max_digits=18, decimal_places=6, null=False, blank=False, default=0
    )
    costo_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    precio_unitario = models.DecimalField(
        max_digits=18, decimal_places=6, null=False, blank=False, default=0
    )
    precio_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    impuesto_iva = models.ForeignKey(
        DianTarifaIva,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="impuestos_iva_documentos_items",
    )
    impuesto_iva_porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, default=0
    )
    impuesto_inc = models.ForeignKey(
        DianTarifaInc,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="impuestos_inc_documentos_items",
    )
    impuesto_inc_porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, default=0
    )
    ibua_contenido = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, default=0
    )
    ibua_tarifa = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, default=0
    )
    ibua_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=True, blank=True, default=0
    )
    icui_tarifa = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, default=0
    )
    icui_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=True, blank=True, default=0
    )
    licor_tarifa = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, default=0
    )
    licor_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=True, blank=True, default=0
    )
    cigarrillo_tarifa = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, default=0
    )
    cigarrillo_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=True, blank=True, default=0
    )
    impuesto_icl_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=True, blank=True, default=0
    )
    impuesto_icl_total = models.DecimalField(
        max_digits=11, decimal_places=2, null=True, blank=True, default=0
    )
    descuento_porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, default=0
    )
    descuento_valor = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, default=0
    )
    bodega_destino = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="bodegas_destino_documentos_items",
    )
    traslado_costo_unitario = models.DecimalField(
        max_digits=18, decimal_places=6, null=False, blank=False, default=0
    )
    traslado_costo_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_base = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_iva = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_base_inc = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_inc = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_descuento = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_gran_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    observaciones = models.TextField(null=True, blank=True)
    origen_movimiento = models.SmallIntegerField(
        choices=OrigenChoices.choices,
        null=True,
        blank=True,
        default=None,
        verbose_name=_("origen movimiento"),
    )
    item_origen = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="items_consumo_kit",
        verbose_name=_("item origen"),
    )
    cantidad_procesada = models.DecimalField(
        max_digits=20,
        decimal_places=6,
        null=False,
        blank=False,
        default=0,
        verbose_name=_("cantidad procesada"),
        help_text=_("Suma de cantidades generadas hacia documentos destino."),
    )
    cantidad_pendiente = models.DecimalField(
        max_digits=20,
        decimal_places=6,
        null=False,
        blank=False,
        default=0,
        verbose_name=_("cantidad pendiente"),
        help_text=_("cantidad - cantidad_procesada."),
    )
    estado_procesamiento = models.SmallIntegerField(
        choices=EstadoProcesamientoItemChoices.choices,
        default=EstadoProcesamientoItemChoices.PENDIENTE,
        db_index=True,
        verbose_name=_("estado procesamiento"),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = "documento item"
        verbose_name_plural = "documentos items"
        ordering = ["numero_item"]
        db_table = "inm_documento_item"
        indexes = [
            models.Index(fields=["documento"]),
            models.Index(fields=["estado_procesamiento"]),
        ]
        unique_together = ["documento", "numero_item"]

    def __str__(self):
        return f"Item {self.numero_item} - {self.producto.descripcion}"

    def __repr__(self):
        doc = self.documento
        codigo = doc.tipo_de_documento.codigo
        return (
            f"DocumentoItem(id={self.id}, documento={codigo} - "
            f"{doc.prefijo} - {doc.numero_documento}, "
            f"numero_item={self.numero_item})"
        )

    def save(self, *args, **kwargs):
        # Solo inicializa pendiente al crear. El recálculo ante cambios de
        # cantidad o relaciones vive en DocumentoGeneracionService
        # (sincronizar_cantidad_item_origen / recalcular_procesamiento_item).
        if self._state.adding and self.cantidad_procesada == 0:
            self.cantidad_pendiente = self.cantidad
            self.estado_procesamiento = EstadoProcesamientoItemChoices.PENDIENTE
        super().save(*args, **kwargs)

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="numero_item", titulo=LBL_NUM_ITEM),
            ExportarColumnaProp(llave=LLAVE_BODEGA_DESC, titulo="Bodega"),
            ExportarColumnaProp(llave=LLAVE_PRODUCTO_DESC, titulo="Producto"),
            ExportarColumnaProp(
                llave="centro_costo.descripcion", titulo="Centro de costo"
            ),
            ExportarColumnaProp(llave="tercero.nombre", titulo="Tercero"),
            ExportarColumnaProp(llave="cantidad", titulo="Cantidad"),
            ExportarColumnaProp(llave="costo_unitario", titulo=LBL_COSTO_UNITARIO),
            ExportarColumnaProp(llave="costo_total", titulo=LBL_COSTO_TOTAL),
            ExportarColumnaProp(llave="precio_unitario", titulo=LBL_PRECIO_UNITARIO),
            ExportarColumnaProp(llave="precio_total", titulo=LBL_PRECIO_TOTAL),
            ExportarColumnaProp(
                llave="impuesto_iva.descripcion", titulo="Impuesto iva"
            ),
            ExportarColumnaProp(
                llave="impuesto_inc.descripcion", titulo="Impuesto inc"
            ),
            ExportarColumnaProp(llave="ibua_contenido", titulo="Ibua contenido"),
            ExportarColumnaProp(llave="ibua_tarifa", titulo="Ibua tarifa"),
            ExportarColumnaProp(llave="icui_tarifa", titulo="Icuí tarifa"),
            ExportarColumnaProp(llave="icui_valor", titulo="Icuí valor"),
            ExportarColumnaProp(llave="ibua_valor", titulo="Ibua valor"),
            ExportarColumnaProp(
                llave="impuesto_icl_valor", titulo="Impuesto icl valor"
            ),
            ExportarColumnaProp(
                llave="impuesto_icl_total", titulo="Impuesto icl total"
            ),
            ExportarColumnaProp(llave="descuento_porcentaje", titulo=LBL_DESC_PCT),
            ExportarColumnaProp(llave="descuento_valor", titulo=LBL_DESC_VALOR),
            ExportarColumnaProp(
                llave="bodega_destino.descripcion", titulo=LBL_BODEGA_DESTINO
            ),
            ExportarColumnaProp(
                llave="traslado_costo_unitario", titulo=LBL_TRASLADO_UNIT
            ),
            ExportarColumnaProp(
                llave="traslado_costo_total", titulo=LBL_TRASLADO_TOTAL
            ),
            ExportarColumnaProp(llave="tot_valor_total", titulo=LBL_TOT_VALOR),
            ExportarColumnaProp(llave="tot_base", titulo=LBL_TOT_BASE),
            ExportarColumnaProp(llave="tot_valor_iva", titulo="Tot valor iva"),
            ExportarColumnaProp(llave="tot_base_inc", titulo="Tot base inc"),
            ExportarColumnaProp(llave="tot_valor_inc", titulo="Tot valor inc"),
            ExportarColumnaProp(llave="tot_descuento", titulo=LBL_TOT_DESC),
            ExportarColumnaProp(llave="tot_gran_total", titulo=LBL_TOT_GRAN),
            ExportarColumnaProp(llave="observaciones", titulo="Observaciones"),
            ExportarColumnaProp(
                llave="created_at", titulo=LBL_FECHA_CREACION, es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo=LBL_FECHA_ACTUALIZACION, es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="documento_prefijo", titulo="Prefijo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="numero_item", titulo=LBL_NUM_ITEM, tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="bodega_descripcion", titulo="Bodega", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="producto_descripcion", titulo="Producto", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="centro_costo_descripcion", titulo="Centro de costo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="tercero_nombre", titulo="Tercero", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="cantidad", titulo="Cantidad", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="costo_unitario", titulo=LBL_COSTO_UNITARIO, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="costo_total", titulo=LBL_COSTO_TOTAL, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="precio_unitario", titulo=LBL_PRECIO_UNITARIO, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="precio_total", titulo=LBL_PRECIO_TOTAL, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_iva_descripcion", titulo="Impuesto iva", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_inc_descripcion", titulo="Impuesto inc", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="ibua_contenido", titulo="Ibua contenido", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="ibua_tarifa", titulo="Ibua tarifa", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="ibua_valor", titulo="Ibua valor", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="icui_tarifa", titulo="Icuí tarifa", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="icui_valor", titulo="Icuí valor", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_icl_valor", titulo="Impuesto icl valor", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_icl_total", titulo="Impuesto icl total", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="descuento_porcentaje", titulo=LBL_DESC_PCT, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="descuento_valor", titulo=LBL_DESC_VALOR, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="bodega_destino_descripcion", titulo=LBL_BODEGA_DESTINO, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="traslado_costo_unitario",
                titulo=LBL_TRASLADO_UNIT,
                tipo=float,
            ),
            CampoDescripcionTipoImportar(
                llave="traslado_costo_total", titulo=LBL_TRASLADO_TOTAL, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_valor_total", titulo=LBL_TOT_VALOR, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_base", titulo=LBL_TOT_BASE, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_valor_iva", titulo="Tot valor iva", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_base_inc", titulo="Tot base inc", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_valor_inc", titulo="Tot valor inc", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_descuento", titulo=LBL_TOT_DESC, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_gran_total", titulo=LBL_TOT_GRAN, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="observaciones", titulo="Observaciones", tipo=str
            ),
        ]


@auditlog.register()
class DocumentoItemHistorial(CreateUpdateMixin):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_items_historial",
    )
    numero_item = models.PositiveSmallIntegerField(null=False, blank=False)
    bodega_descripcion = models.CharField(max_length=250, null=True, blank=True)
    producto_codigo = models.CharField(max_length=100, null=True, blank=True)
    producto_descripcion = models.CharField(max_length=250, null=True, blank=True)
    cantidad = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    costo_unitario = models.DecimalField(
        max_digits=18, decimal_places=6, null=False, blank=False, default=0
    )
    costo_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    precio_unitario = models.DecimalField(
        max_digits=18, decimal_places=6, null=False, blank=False, default=0
    )
    precio_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    impuesto_iva_porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, null=False, blank=False, default=0
    )
    impuesto_inc_porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, null=False, blank=False, default=0
    )
    ibua_contenido = models.DecimalField(
        max_digits=8, decimal_places=2, null=False, blank=False, default=0
    )
    ibua_tarifa = models.DecimalField(
        max_digits=8, decimal_places=2, null=False, blank=False, default=0
    )
    ibua_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=False, blank=False, default=0
    )
    icui_tarifa = models.DecimalField(
        max_digits=8, decimal_places=2, null=False, blank=False, default=0
    )
    icui_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=False, blank=False, default=0
    )
    impuesto_icl_valor = models.DecimalField(
        max_digits=11, decimal_places=2, null=False, blank=False, default=0
    )
    impuesto_icl_total = models.DecimalField(
        max_digits=11, decimal_places=2, null=False, blank=False, default=0
    )
    descuento_porcentaje = models.DecimalField(
        max_digits=5, decimal_places=2, null=False, blank=False, default=0
    )
    descuento_valor = models.DecimalField(
        max_digits=12, decimal_places=2, null=False, blank=False, default=0
    )
    bodega_destino_descripcion = models.CharField(max_length=250, null=True, blank=True)
    traslado_costo_unitario = models.DecimalField(
        max_digits=18, decimal_places=6, null=False, blank=False, default=0
    )
    traslado_costo_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_base = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_iva = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_base_inc = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_valor_inc = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_descuento = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    tot_gran_total = models.DecimalField(
        max_digits=20, decimal_places=6, null=False, blank=False, default=0
    )
    observaciones = models.TextField(null=True, blank=True)

    class Meta:
        app_label = "inventory"
        verbose_name = "documento anulado item"
        verbose_name_plural = "documentos items anulados"
        ordering = ["-created_at"]
        db_table = "inm_documento_anulado_item"
        indexes = [
            models.Index(fields=["documento_id"]),
        ]

    def __str__(self):
        desc = self.producto_descripcion or "Sin descripción"
        return f"Historial Item {self.numero_item} - {desc}"

    def __repr__(self):
        doc = self.documento_id
        codigo = doc.tipo_de_documento.codigo
        return (
            f"DocumentoItemHistorial(id={self.id}, documento_id={codigo} - "
            f"{doc.prefijo} - {doc.numero_documento}, "
            f"numero_item={self.numero_item})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="documento_id.tipo_de_documento.codigo",
                titulo=LBL_TIPO_DOCUMENTO,
            ),
            ExportarColumnaProp(llave="documento_id.prefijo", titulo="Prefijo"),
            ExportarColumnaProp(
                llave="documento_id.numero_documento", titulo=LBL_NUM_DOCUMENTO
            ),
            ExportarColumnaProp(llave="numero_item", titulo=LBL_NUM_ITEM),
            ExportarColumnaProp(llave="bodega_descripcion", titulo="Bodega"),
            ExportarColumnaProp(llave="producto_codigo", titulo="Código producto"),
            ExportarColumnaProp(
                llave="producto_descripcion", titulo="Descripción producto"
            ),
            ExportarColumnaProp(llave="cantidad", titulo="Cantidad"),
            ExportarColumnaProp(llave="costo_unitario", titulo=LBL_COSTO_UNITARIO),
            ExportarColumnaProp(llave="costo_total", titulo=LBL_COSTO_TOTAL),
            ExportarColumnaProp(llave="precio_unitario", titulo=LBL_PRECIO_UNITARIO),
            ExportarColumnaProp(llave="precio_total", titulo=LBL_PRECIO_TOTAL),
            ExportarColumnaProp(
                llave="impuesto_iva_porcentaje", titulo="Impuesto IVA porcentaje"
            ),
            ExportarColumnaProp(
                llave="impuesto_inc_porcentaje", titulo="Impuesto INC porcentaje"
            ),
            ExportarColumnaProp(llave="ibua_contenido", titulo="IBUA contenido"),
            ExportarColumnaProp(llave="ibua_tarifa", titulo="IBUA tarifa"),
            ExportarColumnaProp(llave="ibua_valor", titulo="IBUA valor"),
            ExportarColumnaProp(llave="icui_tarifa", titulo="ICUI tarifa"),
            ExportarColumnaProp(llave="icui_valor", titulo="ICUI valor"),
            ExportarColumnaProp(
                llave="impuesto_icl_valor", titulo="Impuesto ICL valor"
            ),
            ExportarColumnaProp(
                llave="impuesto_icl_total", titulo="Impuesto ICL total"
            ),
            ExportarColumnaProp(llave="descuento_porcentaje", titulo=LBL_DESC_PCT),
            ExportarColumnaProp(llave="descuento_valor", titulo=LBL_DESC_VALOR),
            ExportarColumnaProp(
                llave="bodega_destino_descripcion", titulo=LBL_BODEGA_DESTINO
            ),
            ExportarColumnaProp(
                llave="traslado_costo_unitario", titulo=LBL_TRASLADO_UNIT
            ),
            ExportarColumnaProp(
                llave="traslado_costo_total", titulo=LBL_TRASLADO_TOTAL
            ),
            ExportarColumnaProp(llave="tot_valor_total", titulo=LBL_TOT_VALOR),
            ExportarColumnaProp(llave="tot_base", titulo=LBL_TOT_BASE),
            ExportarColumnaProp(llave="tot_valor_iva", titulo="Tot valor IVA"),
            ExportarColumnaProp(llave="tot_base_inc", titulo="Tot base INC"),
            ExportarColumnaProp(llave="tot_valor_inc", titulo="Tot valor INC"),
            ExportarColumnaProp(llave="tot_descuento", titulo=LBL_TOT_DESC),
            ExportarColumnaProp(llave="tot_gran_total", titulo=LBL_TOT_GRAN),
            ExportarColumnaProp(llave="observaciones", titulo="Observaciones"),
            ExportarColumnaProp(
                llave="created_at", titulo=LBL_FECHA_CREACION, es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo=LBL_FECHA_ACTUALIZACION, es_fecha=True
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="documento_id_prefijo", titulo="Prefijo documento", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="documento_id_numero_documento",
                titulo=LBL_NUM_DOCUMENTO,
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="numero_item", titulo=LBL_NUM_ITEM, tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="bodega_descripcion", titulo="Bodega", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="producto_codigo", titulo="Código producto", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="producto_descripcion", titulo="Descripción producto", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="cantidad", titulo="Cantidad", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="costo_unitario", titulo=LBL_COSTO_UNITARIO, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="costo_total", titulo=LBL_COSTO_TOTAL, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="precio_unitario", titulo=LBL_PRECIO_UNITARIO, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="precio_total", titulo=LBL_PRECIO_TOTAL, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_iva_porcentaje",
                titulo="Impuesto IVA porcentaje",
                tipo=float,
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_inc_porcentaje",
                titulo="Impuesto INC porcentaje",
                tipo=float,
            ),
            CampoDescripcionTipoImportar(
                llave="ibua_contenido", titulo="IBUA contenido", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="ibua_tarifa", titulo="IBUA tarifa", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="ibua_valor", titulo="IBUA valor", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="icui_tarifa", titulo="ICUI tarifa", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="icui_valor", titulo="ICUI valor", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_icl_valor", titulo="Impuesto ICL valor", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="impuesto_icl_total", titulo="Impuesto ICL total", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="descuento_porcentaje", titulo=LBL_DESC_PCT, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="descuento_valor", titulo=LBL_DESC_VALOR, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="bodega_destino_descripcion", titulo=LBL_BODEGA_DESTINO, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="traslado_costo_unitario",
                titulo=LBL_TRASLADO_UNIT,
                tipo=float,
            ),
            CampoDescripcionTipoImportar(
                llave="traslado_costo_total", titulo=LBL_TRASLADO_TOTAL, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_valor_total", titulo=LBL_TOT_VALOR, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_base", titulo=LBL_TOT_BASE, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_valor_iva", titulo="Tot valor IVA", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_base_inc", titulo="Tot base INC", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_valor_inc", titulo="Tot valor INC", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_descuento", titulo=LBL_TOT_DESC, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="tot_gran_total", titulo=LBL_TOT_GRAN, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="observaciones", titulo="Observaciones", tipo=str
            ),
        ]


@auditlog.register()
class DocumentoAuditoria(CreateUpdateMixin):
    """
    Auditoría funcional de documento en POS: ítems (crear/modificar/eliminar) y cabecera
    u otros cambios de documento vía ``modificar_documento`` (precuenta, pago,
    anulación, tercero/vendedor, etc.).
    """

    ACCION_CREAR_ITEM = "crear_item"
    ACCION_MODIFICAR_ITEM = "modificar_item"
    ACCION_ELIMINAR_ITEM = "eliminar_item"
    ACCION_MODIFICAR_DOCUMENTO = "modificar_documento"
    ACCIONES = (
        (ACCION_CREAR_ITEM, "Crear ítem"),
        (ACCION_MODIFICAR_ITEM, "Modificar ítem"),
        (ACCION_ELIMINAR_ITEM, "Eliminar ítem"),
        (ACCION_MODIFICAR_DOCUMENTO, "Modificar documento"),
    )

    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_auditorias",
    )
    documento_item = models.ForeignKey(
        "DocumentoItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_auditorias",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documentos_auditorias",
    )
    accion = models.CharField(max_length=20, choices=ACCIONES)
    motivo = models.TextField(null=True, blank=True)
    datos_anteriores = models.JSONField(default=dict, null=True, blank=True)
    datos_nuevos = models.JSONField(default=dict, null=True, blank=True)

    class Meta:
        app_label = "inventory"
        verbose_name = "documento auditoría"
        verbose_name_plural = "documentos auditorías"
        ordering = ["-created_at"]
        db_table = "inm_documento_auditoria"
        indexes = [
            models.Index(fields=["documento"]),
            models.Index(fields=["documento_item"]),
            models.Index(fields=["accion"]),
        ]

    def __str__(self):
        return f"{self.accion} - doc={self.documento_id} item={self.documento_item_id}"

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return []

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return []


@auditlog.register()
class DocumentoResoluciones(models.Model):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_resoluciones",
        null=False,
        blank=False,
    )
    resolucion = models.ForeignKey(
        Resolucion,
        on_delete=models.RESTRICT,
        related_name="documentos_resoluciones",
        null=False,
        blank=False,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = "documento resolución"
        verbose_name_plural = "documentos resoluciones"
        db_table = "inm_documento_resolución"
        indexes = [
            models.Index(fields=["documento"]),
        ]
        unique_together = ["documento", "resolucion"]

    def __str__(self):
        doc = self.documento
        res = self.resolucion.numero_resolucion
        return f"{doc.prefijo} - {doc.numero_documento} - {res}"

    def __repr__(self):
        doc = self.documento
        res = self.resolucion.numero_resolucion
        return (
            f"DocumentoResoluciones(id={self.id}, "
            f"documento={doc.prefijo} - {doc.numero_documento}, "
            f"resolucion={res})"
        )


@auditlog.register()
class SaldoProducto(CreateUpdateMixin):
    anio = models.PositiveSmallIntegerField(
        null=False,
        blank=False,
        validators=[MinValueValidator(2000), MaxValueValidator(3000)],
    )
    mes = models.PositiveSmallIntegerField(
        null=False,
        blank=False,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        related_name="saldo_productos",
        null=False,
        blank=False,
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.RESTRICT,
        related_name="saldo_productos",
        null=False,
        blank=False,
    )
    saldo_total = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    costo_total = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    ultimo_costo = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )

    class Meta:
        app_label = "inventory"
        verbose_name = "saldo producto"
        verbose_name_plural = "saldo productos"
        ordering = ["-anio", "-mes"]
        db_table = "ine_saldo_producto"
        indexes = [
            models.Index(fields=["anio", "mes", "bodega", "producto"]),
        ]
        unique_together = ["anio", "mes", "bodega", "producto"]

    def __str__(self):
        return (
            f"{self.producto.descripcion} - {self.anio} - {self.mes} - "
            f"{self.bodega.descripcion}"
        )

    def __repr__(self):
        prod = self.producto.descripcion
        bodega = self.bodega.descripcion
        return (
            f"SaldoProducto(id={self.id}, producto={prod}, anio={self.anio}, "
            f"mes={self.mes}, bodega={bodega})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave=LLAVE_PRODUCTO_DESC, titulo="Producto"),
            ExportarColumnaProp(llave="anio", titulo="Año"),
            ExportarColumnaProp(llave="mes", titulo="Mes"),
            ExportarColumnaProp(llave=LLAVE_BODEGA_DESC, titulo="Bodega"),
            ExportarColumnaProp(llave="saldo_total", titulo="Saldo total"),
            ExportarColumnaProp(llave="costo_total", titulo=LBL_COSTO_TOTAL),
            ExportarColumnaProp(llave="ultimo_costo", titulo="Último costo"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave=LLAVE_PRODUCTO_DESC, titulo="Producto", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="anio", titulo="Año", tipo=int),
            CampoDescripcionTipoImportar(llave="mes", titulo="Mes", tipo=int),
            CampoDescripcionTipoImportar(
                llave=LLAVE_BODEGA_DESC, titulo="Bodega", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="saldo_total", titulo="Saldo total", tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="costo_total", titulo=LBL_COSTO_TOTAL, tipo=float
            ),
            CampoDescripcionTipoImportar(
                llave="ultimo_costo", titulo="Último costo", tipo=float
            ),
        ]


@auditlog.register()
class DocumentoElectronico(CreateUpdateMixin):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_electronicos",
    )
    estado_envio = models.SmallIntegerField(
        choices=EstadoEnvioChoices.choices,
        null=False,
        blank=False,
        default=EstadoEnvioChoices.SIN_ENVIAR,
    )
    fecha_hora_aceptacion = models.DateTimeField(null=True, blank=True)
    fecha_hora_envio = models.DateTimeField(null=True, blank=True)
    cufe = models.CharField(max_length=100, null=True, blank=True)
    consecutivo_documento = models.CharField(max_length=50, null=True, blank=True)
    response_respuesta = models.CharField(max_length=20, null=True, blank=True)
    response_fecha_hora = models.DateTimeField(null=True, blank=True)
    response_resultado = models.CharField(max_length=50, null=True, blank=True)
    response_mensaje = models.TextField(null=True, blank=True)
    documento_xml = models.TextField(null=True, blank=True)
    request_object = models.TextField(null=True, blank=True)
    response_object = models.TextField(null=True, blank=True)
    acuse_estado = models.SmallIntegerField(
        choices=EstadoAcuseChoices.choices,
        null=False,
        blank=False,
        default=EstadoAcuseChoices.REALIZADO,
    )
    acuse_respuesta = models.SmallIntegerField(
        choices=EstadoRespuestaAcuseChoices.choices,
        null=True,
        blank=True,
        default=EstadoRespuestaAcuseChoices.ESPERANDO,
    )
    acuse_comentario = models.TextField(null=True, blank=True)
    motivo_nota_dian = models.ForeignKey(
        DianMotivosNotasDC,
        on_delete=models.RESTRICT,
        related_name="motivos_nota_dian_documentos_electronicos",
        null=True,
        blank=True,
    )
    contingencia_tipo_doc = models.SmallIntegerField(
        choices=ContingenciaTipoDocChoices.choices,
        null=True,
        blank=True,
        default=ContingenciaTipoDocChoices.CONTINGENCIA,
    )
    tipo_de_operacion_dian = models.ForeignKey(
        DianTiposOperaciones,
        on_delete=models.RESTRICT,
        related_name="tipos_de_operacion_dian_documentos_electronicos",
        null=True,
        blank=True,
    )
    es_sector_salud = models.BooleanField(null=False, blank=False, default=False)

    nota_credito_sin_doc_referenciado = models.BooleanField(
        null=False, blank=False, default=False
    )
    nota_debito_sin_doc_referenciado = models.BooleanField(
        null=False, blank=False, default=False
    )
    motivo_nota_cd_dian = models.ForeignKey(
        DianMotivosNotasDC,
        on_delete=models.RESTRICT,
        related_name="motivos_nota_cd_dian_documentos_electronicos",
        null=True,
        blank=True,
    )
    motivo_nota_ds_dian = models.ForeignKey(
        DianMotivosNotasDC,
        on_delete=models.RESTRICT,
        related_name="motivos_nota_ds_dian_documentos_electronicos",
        null=True,
        blank=True,
    )
    nota_credito_con_doc_referenciado = models.BooleanField(
        null=False, blank=False, default=False
    )
    nota_debito_con_doc_referenciado = models.BooleanField(
        null=False, blank=False, default=False
    )
    inc_folio = models.ForeignKey(
        "core.IncFolio",
        on_delete=models.RESTRICT,
        related_name="documentos_electronicos",
        null=True,
        blank=True,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = "documento electrónico"
        verbose_name_plural = "documentos electrónicos"
        db_table = "inm_documento_electronico"
        indexes = [
            models.Index(fields=["documento"]),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return _documento_cabecera_str(self.documento)

    def __repr__(self):
        return (
            f"DocumentoElectronico(id={self.id}, "
            f"documento={_documento_cabecera_str(self.documento)})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave=LLAVE_DOC_TIPO_CODIGO, titulo=LBL_TIPO_DOCUMENTO),
            ExportarColumnaProp(llave=LLAVE_DOC_PREFIJO, titulo="Prefijo"),
            ExportarColumnaProp(llave=LLAVE_DOC_NUMERO, titulo=LBL_NUM_DOCUMENTO),
            ExportarColumnaProp(llave="estado_envio", titulo="Estado envio"),
            ExportarColumnaProp(
                llave="fecha_hora_envio", titulo="Fecha hora envio", es_fecha=True
            ),
            ExportarColumnaProp(llave="cufe", titulo="CUFE"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_TIPO_CODIGO,
                titulo=LBL_TIPO_DOCUMENTO,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_PREFIJO, titulo="Prefijo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_NUMERO,
                titulo=LBL_NUM_DOCUMENTO,
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="estado_envio", titulo="Estado envio", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="fecha_hora_envio", titulo="Fecha hora envio", tipo=datetime
            ),
            CampoDescripcionTipoImportar(llave="cufe", titulo="CUFE", tipo=str),
        ]


@auditlog.register()
class DocumentoElectronicoLogs(models.Model):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.RESTRICT,
        related_name="documentos_electronicos_logs",
        null=False,
        blank=False,
    )
    fecha_hora = models.DateTimeField(null=False, blank=False)

    observaciones = models.TextField(null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = "documento electrónico log"
        verbose_name_plural = "documentos electrónicos logs"
        db_table = "inm_documento_electronico_log"
        indexes = [
            models.Index(fields=["documento"]),
        ]

    def __str__(self):
        cab = _documento_cabecera_str(self.documento)
        return f"{cab} - {self.fecha_hora}"

    def __repr__(self):
        cab = _documento_cabecera_str(self.documento)
        return (
            f"DocumentoElectronicoLogs(id={self.id}, documento={cab}, "
            f"fecha_hora={self.fecha_hora}, "
            f"observaciones={self.observaciones})"
        )


@auditlog.register()
class DocumentoElectronicoEnvioWhatsapp(CreateUpdateMixin):
    """
    Registro de intentos de envío del documento electrónico por WhatsApp.
    """

    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="envios_whatsapp",
    )
    documento_electronico = models.ForeignKey(
        DocumentoElectronico,
        on_delete=models.CASCADE,
        related_name="envios_whatsapp",
        null=True,
        blank=True,
    )
    telefono_destino = models.CharField(max_length=50)
    exito = models.BooleanField(default=False)
    mensaje = models.TextField(null=True, blank=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("envío WhatsApp documento electrónico")
        verbose_name_plural = _("envíos WhatsApp documento electrónico")
        db_table = "inm_documento_electr_envio_whatsapp"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["documento_electronico", "-created_at"]),
            models.Index(fields=["documento", "-created_at"]),
        ]

    def __str__(self):
        estado = "OK" if self.exito else "Error"
        return f"WhatsApp doc {self.documento_id} → {self.telefono_destino} ({estado})"

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="documento.id", titulo="Documento ID"),
            ExportarColumnaProp(
                llave="documento_electronico.id", titulo="Documento electrónico ID"
            ),
            ExportarColumnaProp(llave="telefono_destino", titulo="Teléfono destino"),
            ExportarColumnaProp(llave="exito", titulo="Éxito"),
            ExportarColumnaProp(llave="mensaje", titulo="Mensaje"),
            ExportarColumnaProp(llave="created_at", titulo=LBL_FECHA_CREACION),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="documento.id", titulo="Documento ID", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="documento_electronico.id",
                titulo="Documento electrónico ID",
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="telefono_destino", titulo="Teléfono destino", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="exito", titulo="Éxito", tipo=bool),
            CampoDescripcionTipoImportar(llave="mensaje", titulo="Mensaje", tipo=str),
        ]


@auditlog.register()
class DocumentoPago(models.Model):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.RESTRICT,
        related_name="documentos_pagos",
        null=False,
        blank=False,
    )
    forma_pago = models.ForeignKey(
        FormaDePago,
        on_delete=models.RESTRICT,
        related_name="formas_de_pago_documentos_pagos",
        null=False,
        blank=False,
    )
    valor_pago = models.DecimalField(
        max_digits=20,
        decimal_places=6,
        null=False,
        blank=False,
        default=0,
        validators=[MinValueValidator(0)],
    )
    valor_cambio = models.DecimalField(
        max_digits=20, decimal_places=6, null=True, blank=True, default=0
    )
    valor_propina = models.DecimalField(
        max_digits=20, decimal_places=6, null=True, blank=True, default=0
    )
    es_domicilio = models.BooleanField(
        _("Es pago de domicilio"),
        default=False,
        null=False,
        blank=False,
    )
    es_aplicacion_abono_separado = models.BooleanField(
        _("Es aplicación de abono de separado (no es cobro nuevo)"),
        default=False,
        null=False,
        blank=False,
    )
    usuario = models.ForeignKey(
        to=User,
        on_delete=models.RESTRICT,
        related_name="usuarios_documentos_pagos",
        null=False,
        blank=False,
    )
    created_at = models.DateTimeField(null=False, blank=False, auto_now_add=True)

    class Meta:
        app_label = "inventory"
        verbose_name = "documento pago"
        verbose_name_plural = "documentos pagos"
        ordering = ["-created_at"]
        db_table = "inm_documento_pago"
        indexes = [
            models.Index(fields=["documento", "forma_pago"]),
        ]
        unique_together = [
            "documento",
            "forma_pago",
            "es_domicilio",
            "es_aplicacion_abono_separado",
        ]

    def __str__(self):
        cab = _documento_cabecera_str(self.documento)
        return f"{cab} - {self.forma_pago.descripcion}"

    def __repr__(self):
        return f"DocumentoPago(id={self.id}, documento={self.documento.display_name}"


class SaldoProductoLog(models.Model):
    """Tabla de logs específica para movimientos de saldos de inventario.

    Más compacta y dinámica que audit_logentry, enfocada en lo necesario para saldos.
    """

    # Relaciones principales
    documento_item = models.ForeignKey(
        DocumentoItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="logs_saldos",
        verbose_name=_("item de documento"),
        db_index=True,
    )
    documento = models.ForeignKey(
        Documento,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="logs_saldos",
        verbose_name=_("documento"),
        db_index=True,
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="logs_saldos",
        verbose_name=_("producto"),
        db_index=True,
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="logs_saldos",
        verbose_name=_("bodega"),
        db_index=True,
    )
    bodega_destino = models.ForeignKey(
        Bodega,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="logs_saldos_destino",
        verbose_name=_("bodega destino"),
        db_index=True,
    )

    # Campos de movimiento
    accion = models.CharField(
        max_length=50,
        db_index=True,
        verbose_name=_("acción"),
        help_text=_("ADICIONAR, MODIFICAR, ELIMINAR, REVERSO_MODIFICACION"),
    )
    contexto = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name=_("contexto"),
        help_text=_(
            "Insert, Update-old, Update-new, Delete, Traslado-origen, Traslado-destino"
        ),
    )
    delta_cantidad = models.DecimalField(
        max_digits=21,
        decimal_places=6,
        verbose_name=_("delta cantidad"),
        help_text=_(
            "Cambio en la cantidad (positivo para entrada, negativo para salida)"
        ),
    )
    delta_costo = models.DecimalField(
        max_digits=21,
        decimal_places=6,
        verbose_name=_("delta costo"),
        help_text=_("Cambio en el costo total"),
    )
    saldo_final = models.DecimalField(
        max_digits=21,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name=_("saldo final"),
        help_text=_("Saldo total después del movimiento"),
    )
    costo_final = models.DecimalField(
        max_digits=21,
        decimal_places=6,
        null=True,
        blank=True,
        verbose_name=_("costo final"),
        help_text=_("Costo total después del movimiento"),
    )

    # Mensaje descriptivo
    mensaje = models.TextField(
        blank=True,
        default="",
        verbose_name=_("mensaje"),
        help_text=_("Mensaje descriptivo del movimiento"),
    )

    # Timestamp
    timestamp = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        verbose_name=_("fecha y hora"),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("log de saldo")
        verbose_name_plural = _("logs de saldos")
        ordering = ["-timestamp"]
        db_table = "ine_saldo_producto_log"
        indexes = [
            models.Index(fields=["-timestamp"]),
            models.Index(fields=["producto", "-timestamp"]),
            models.Index(fields=["bodega", "-timestamp"]),
            models.Index(fields=["documento", "-timestamp"]),
            models.Index(fields=["accion", "-timestamp"]),
        ]

    def __str__(self):
        producto_str = str(self.producto) if self.producto else "N/A"
        return f"{self.accion} - {producto_str} - {self.timestamp}"

    def __repr__(self):
        return (
            f"SaldoProductoLog(id={self.id}, accion={self.accion}, "
            f"producto_id={self.producto_id}, delta_cantidad={self.delta_cantidad})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


class TmpSaldosVerificacion(models.Model):
    usuario = models.ForeignKey(
        User,
        on_delete=models.RESTRICT,
        related_name="tmp_saldos_verificacion",
        null=False,
        blank=False,
    )
    identificador = models.CharField(max_length=14, null=False, blank=False)
    anio = models.PositiveSmallIntegerField(null=False, blank=False)
    mes = models.PositiveSmallIntegerField(null=False, blank=False)
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.CASCADE,
        related_name="tmp_saldos_verificacion",
        null=False,
        blank=False,
    )
    producto = models.ForeignKey(
        Producto,
        on_delete=models.CASCADE,
        related_name="tmp_saldos_verificacion",
        null=False,
        blank=False,
    )
    saldo_sistema = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    costo_sistema = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    saldo_calculado = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    costo_calculado = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    saldo_ajuste = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    costo_ajuste = models.DecimalField(
        max_digits=21, decimal_places=6, null=False, blank=False, default=0
    )
    created_at = models.DateTimeField(null=False, blank=False, auto_now_add=True)

    class Meta:
        app_label = "inventory"
        verbose_name = "tmp saldo verificación"
        verbose_name_plural = "tmp saldos verificación"
        ordering = ["-created_at"]
        db_table = "tmp_saldo_verificacion"
        indexes = [
            models.Index(fields=["usuario"]),
            models.Index(fields=["identificador"]),
            models.Index(fields=["anio"]),
            models.Index(fields=["mes"]),
            models.Index(fields=["bodega"]),
            models.Index(fields=["producto"]),
        ]

    def __str__(self):
        return (
            f"{self.identificador} - {self.anio} - {self.mes} - "
            f"{self.bodega.descripcion} - {self.producto.descripcion}"
        )

    def __repr__(self):
        bodega = self.bodega.descripcion
        producto = self.producto.descripcion
        return (
            f"TmpSaldosVerificacion(id={self.id}, "
            f"identificador={self.identificador}, anio={self.anio}, "
            f"mes={self.mes}, bodega={bodega}, producto={producto})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


class DocumentosAdjuntos(CreateUpdateMixin):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_adjuntos",
    )
    titulo = models.CharField(max_length=255, null=False, blank=False)
    extension = models.CharField(max_length=5, blank=True)
    recurso = models.CharField(max_length=255, null=False, blank=False)
    observaciones = models.TextField(blank=True)
    usuario = models.ForeignKey(
        to=User,
        on_delete=models.RESTRICT,
        related_name="usuarios_documentos_adjuntos_documentos",
        null=False,
        blank=False,
    )

    class Meta:
        app_label = "inventory"
        verbose_name = "documento adjunto"
        verbose_name_plural = "documentos adjuntos"
        ordering = ["-created_at"]
        db_table = "inm_documento_adjunto"
        indexes = [
            models.Index(fields=["documento"]),
        ]

    def __str__(self):
        cab = _documento_cabecera_str(self.documento)
        return f"{cab} - {self.titulo}"

    def __repr__(self):
        cab = _documento_cabecera_str(self.documento)
        return (
            f"DocumentosAdjuntos(id={self.id}, documento={cab}, "
            f"titulo={self.titulo}, extension={self.extension}, "
            f"recurso={self.recurso}, observaciones={self.observaciones}, "
            f"usuario={self.usuario.username})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave=LLAVE_DOC_TIPO_CODIGO, titulo=LBL_TIPO_DOCUMENTO),
            ExportarColumnaProp(llave=LLAVE_DOC_PREFIJO, titulo="Prefijo"),
            ExportarColumnaProp(llave=LLAVE_DOC_NUMERO, titulo=LBL_NUM_DOCUMENTO),
            ExportarColumnaProp(llave="titulo", titulo="Título"),
            ExportarColumnaProp(llave="extension", titulo="Extensión"),
            ExportarColumnaProp(llave="recurso", titulo="Recurso"),
            ExportarColumnaProp(llave="observaciones", titulo="Observaciones"),
            ExportarColumnaProp(llave=LLAVE_USUARIO, titulo="Usuario"),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_TIPO_CODIGO,
                titulo=LBL_TIPO_DOCUMENTO,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_PREFIJO, titulo="Prefijo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_NUMERO,
                titulo=LBL_NUM_DOCUMENTO,
                tipo=int,
            ),
            CampoDescripcionTipoImportar(llave="titulo", titulo="Título", tipo=str),
            CampoDescripcionTipoImportar(
                llave="extension", titulo="Extensión", tipo=str
            ),
            CampoDescripcionTipoImportar(llave="recurso", titulo="Recurso", tipo=str),
            CampoDescripcionTipoImportar(
                llave="observaciones", titulo="Observaciones", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_USUARIO, titulo="Usuario", tipo=str
            ),
        ]


class DocumentoDato(models.Model):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_datos",
    )
    dato = models.SmallIntegerField(
        choices=DocumentoDatoTipoChoices.choices,
        null=False,
        blank=False,
        validators=[MinValueValidator(0), MaxValueValidator(999)],
    )
    valor_numerico = models.DecimalField(
        max_digits=12, decimal_places=4, null=False, blank=False
    )
    valor_texto = models.CharField(max_length=255, null=False, blank=False)
    valor_fecha = models.DateField(null=False, blank=False)

    class Meta:
        app_label = "inventory"
        verbose_name = "documento dato"
        verbose_name_plural = "documentos datos"
        indexes = [
            models.Index(fields=["documento"]),
        ]
        db_table = "inm_documento_dato"

    def __str__(self):
        dato_display = self.get_dato_display()
        cab = _documento_cabecera_str(self.documento)
        return f"{cab} - {dato_display}"

    def __repr__(self):
        dato_display = self.get_dato_display()
        cab = _documento_cabecera_str(self.documento)
        return (
            f"DocumentoDato(id={self.id}, documento={cab}, dato={dato_display}, "
            f"valor_numerico={self.valor_numerico}, "
            f"valor_texto={self.valor_texto}, valor_fecha={self.valor_fecha})"
        )

    @property
    def display_name(self) -> str:
        return str(self)


class DocumentoExportacion(CreateUpdateMixin):
    documento = models.ForeignKey(
        Documento,
        on_delete=models.CASCADE,
        related_name="documentos_exportaciones",
    )
    responsable_encargado = models.CharField(max_length=100, null=False, blank=False)
    lugar_de_salida = models.CharField(max_length=100, null=False, blank=False)
    medio_de_transporte = models.CharField(max_length=100, null=False, blank=False)
    tipo_documento_transporte = models.CharField(
        max_length=100, null=False, blank=False
    )
    numero_documento_transporte = models.CharField(
        max_length=100, null=False, blank=False
    )
    transportadora_tramitadora = models.CharField(
        max_length=100, null=False, blank=False
    )
    pais_origen_mercancia = models.CharField(max_length=100, null=False, blank=False)
    destino = models.CharField(max_length=100, null=False, blank=False)
    medio_de_pago = models.CharField(max_length=100, null=False, blank=False)
    compania_de_seguro = models.CharField(max_length=100, null=False, blank=False)
    observaciones = models.CharField(max_length=100, null=False, blank=False)
    nombre_moneda = models.CharField(max_length=100, null=False, blank=False)
    terminos_entrega = models.CharField(max_length=250, null=False, blank=False)
    riesgo_perdida = models.CharField(max_length=250, null=False, blank=False)
    codigo_responsabilidad = models.CharField(max_length=10, null=False, blank=False)

    class Meta:
        db_table = "inm_documento_exportacion"
        app_label = "inventory"
        verbose_name = "documento exportación"
        verbose_name_plural = "documentos exportaciones"
        indexes = [
            models.Index(fields=["documento"]),
        ]

    def __str__(self):
        return _documento_cabecera_str(self.documento, sufijo="Exportación")

    def __repr__(self):
        return (
            f"DocumentoExportacion(id={self.id}, "
            f"documento={_documento_cabecera_str(self.documento)})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave=LLAVE_DOC_TIPO_CODIGO, titulo=LBL_TIPO_DOCUMENTO),
            ExportarColumnaProp(llave=LLAVE_DOC_PREFIJO, titulo="Prefijo"),
            ExportarColumnaProp(llave=LLAVE_DOC_NUMERO, titulo=LBL_NUM_DOCUMENTO),
            ExportarColumnaProp(
                llave="responsable_encargado", titulo="Responsable encargado"
            ),
            ExportarColumnaProp(llave="lugar_de_salida", titulo="Lugar de salida"),
            ExportarColumnaProp(
                llave="medio_de_transporte", titulo="Medio de transporte"
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_TIPO_CODIGO,
                titulo=LBL_TIPO_DOCUMENTO,
                tipo=str,
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_PREFIJO, titulo="Prefijo", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave=LLAVE_DOC_NUMERO,
                titulo=LBL_NUM_DOCUMENTO,
                tipo=int,
            ),
            CampoDescripcionTipoImportar(
                llave="responsable_encargado", titulo="Responsable encargado", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="lugar_de_salida", titulo="Lugar de salida", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="medio_de_transporte", titulo="Medio de transporte", tipo=str
            ),
        ]
