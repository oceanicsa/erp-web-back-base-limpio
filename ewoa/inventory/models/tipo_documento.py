import uuid
from typing import List

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog
from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.mixins import (
    CampoDescripcionTipoImportar,
    CodigoDescripcionCreateUpdateMixin,
    CreateUpdateMixin,
    crear_campo_importar_con_choices,
)
from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega

LBL_AFECTA_INV = "Afecta inventario"
LBL_CAB_CONTRATO = "Cabecera requiere contrato"
LBL_CAB_DIR = "Cabecera requiere dirección despacho"
LBL_CAB_DOC_EXT = "Cabecera requiere documento externo"
LBL_CAB_DOMICILIO = "Cabecera requiere domicilio"
LBL_CAB_FLETE = "Cabecera requiere flete"
LBL_CAB_FORMA_PAGO = "Cabecera requiere forma de pago"
LBL_CAB_INC_BOLSA = "Cabecera requiere inc. bolsa"
LBL_CAB_OBS = "Cabecera requiere observación"
LBL_CAB_OC = "Cabecera requiere orden de compra"
LBL_CAB_OPERADOR = "Cabecera requiere operador crediticio"
LBL_CAB_PATRON = "Cabecera requiere patrón contable"
LBL_CAB_PROPINA = "Cabecera requiere propina"
LBL_CAB_TERCERO = "Cabecera requiere tercero"
LBL_CAB_VENDEDOR = "Cabecera requiere vendedor"
LBL_CTRL_PRECIO = "Control precio venta"
LBL_DET_CC = "Detalle requiere centro de costo"
LBL_DET_DESC_DIN = "Detalle requiere descuento dinero"
LBL_DET_DESC_PCT = "Detalle requiere descuento porcentaje"
LBL_DET_IMPO = "Detalle requiere tarifa impoconsumo"
LBL_DET_IVA = "Detalle requiere tarifa iva"
LBL_DET_OBS = "Detalle requiere observación"
LBL_DET_TERCERO = "Detalle requiere tercero 01"
LBL_DET_VENDEDOR = "Detalle requiere vendedor"
LBL_ES_ELECTRONICO = "Es documento electrónico"
LBL_FECHA_ACTUALIZACION = "Fecha actualización"
LBL_FECHA_CREACION = "Fecha creación"
LBL_MODO_CONTABILIDAD = "Modo interfaz contabilidad"
LBL_MODO_CXC = "Modo interfaz CxC"
LBL_MODO_CXP = "Modo interfaz CxP"
LBL_REQ_CANTIDAD = "Requiere cantidad"
LBL_SIN_INTERFAZ = "Sin interfaz"
LBL_TIPO_DE_DOCUMENTO = "tipo de documento"
LBL_TIPO_DOCUMENTO = "Tipo documento"
LBL_TOMA_COSTO = "Toma costo promedio"
LLAVE_TIPO_DOC_CODIGO = "tipo_documento.codigo"


class NaturalezaChoices(models.TextChoices):
    ENTRADA = "E", "Entrada"
    TRASLADO = "T", "Traslado"
    SALIDA = "S", "Salida"


class CabReqFormaPagoChoices(models.IntegerChoices):
    NO = 0, "No"
    SI_UNICO = 1, "Si único"
    SI_MULTIPLE = 2, "Si múltiple"


class CabReqTipoDocumentoChoices(models.IntegerChoices):
    NO = 0, "No"
    SI_REQUERIDO = 1, "Si requerido"
    SI_OPCIONAL = 2, "Si opcional"


class CabReqOperadorCrediticioChoices(models.IntegerChoices):
    """
    Solo No (0) u opcional (2); no aplica 'requerido' (1).
    """

    NO = 0, _("No")
    OPCIONAL = 2, _("Si opcional")


class ModoInterfazCxcChoices(models.IntegerChoices):
    """
    Uso del tipo de documento en la interfaz de cuentas por cobrar (CxC).
    """

    SIN_INTERFAZ = 0, _(LBL_SIN_INTERFAZ)
    INTERFAZ_CXC = 1, _("Interfaz a CxC")


class ModoInterfazCxpChoices(models.IntegerChoices):
    """
    Uso del tipo de documento en la interfaz de cuentas por pagar (CxP).
    """

    SIN_INTERFAZ = 0, _(LBL_SIN_INTERFAZ)
    INTERFAZ_CXP = 1, _("Interfaz a CxP")


class ModoInterfazContabilidadChoices(models.IntegerChoices):
    """
    Interfaz automática del tipo de documento hacia contabilidad.
    """

    SIN_INTERFAZ = 0, _(LBL_SIN_INTERFAZ)
    INTERFAZ_CONTABILIDAD = 1, _("Interfaz a Contabilidad")


@auditlog.register()
class TipoDocumento(CodigoDescripcionCreateUpdateMixin):
    uuid = models.UUIDField(
        _("UUID de sincronización"),
        default=uuid.uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    naturaleza = models.CharField(
        _("Naturaleza"),
        max_length=1,
        choices=NaturalezaChoices.choices,
    )
    clase_documento = models.SmallIntegerField(
        _("Clase de documento"), default=10, null=False, blank=False
    )
    afecta_inventario = models.BooleanField(
        _(LBL_AFECTA_INV), default=True, null=False, blank=False
    )
    compromete_inventario = models.BooleanField(
        _("Compromete inventario"),
        default=False,
        null=False,
        blank=False,
        help_text=_(
            "Aparta existencias (disponible = físico − comprometido) sin salida física."
        ),
    )
    requiere_cantidad = models.BooleanField(
        _(LBL_REQ_CANTIDAD), default=True, null=False, blank=False
    )
    toma_costo_promedio = models.BooleanField(
        _(LBL_TOMA_COSTO), default=True, null=False, blank=False
    )
    control_precio_venta = models.BooleanField(
        _(LBL_CTRL_PRECIO), default=False, null=False, blank=False
    )
    cab_req_forma_pago = models.SmallIntegerField(
        _(LBL_CAB_FORMA_PAGO),
        choices=CabReqFormaPagoChoices.choices,
    )
    cab_req_tercero = models.SmallIntegerField(
        _(LBL_CAB_TERCERO),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_dir_despacho = models.SmallIntegerField(
        _(LBL_CAB_DIR),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_patron_contable = models.SmallIntegerField(
        _(LBL_CAB_PATRON),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_documento_externo = models.SmallIntegerField(
        _(LBL_CAB_DOC_EXT),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_vendedor = models.SmallIntegerField(
        _(LBL_CAB_VENDEDOR),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_inc_bolsa = models.SmallIntegerField(
        _(LBL_CAB_INC_BOLSA),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_propina = models.SmallIntegerField(
        _(LBL_CAB_PROPINA),
        choices=CabReqTipoDocumentoChoices.choices,
        default=CabReqTipoDocumentoChoices.NO,
        help_text=_(
            "Si No (0), no se muestra propina al pagar en Facturación ni POS. "
            "Por defecto No (apagado)."
        ),
    )
    inc_bolsa_cantidad_sugerir = models.PositiveIntegerField(
        _("Inc. bolsa cantidad sugerida"), default=0, null=False, blank=False
    )
    cab_req_flete = models.SmallIntegerField(
        _(LBL_CAB_FLETE),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_domicilio = models.SmallIntegerField(
        _(LBL_CAB_DOMICILIO),
        choices=CabReqTipoDocumentoChoices.choices,
        default=CabReqTipoDocumentoChoices.NO,
    )
    cab_req_orden_de_compra = models.SmallIntegerField(
        _(LBL_CAB_OC),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_contrato = models.SmallIntegerField(
        _(LBL_CAB_CONTRATO),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_observacion = models.SmallIntegerField(
        _(LBL_CAB_OBS),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    cab_req_operador_crediticio = models.SmallIntegerField(
        _(LBL_CAB_OPERADOR),
        choices=CabReqOperadorCrediticioChoices.choices,
        default=CabReqOperadorCrediticioChoices.NO,
    )

    det_req_tarifa_iva = models.SmallIntegerField(
        _(LBL_DET_IVA),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    det_req_tarifa_impoconsumo = models.SmallIntegerField(
        _(LBL_DET_IMPO),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    det_req_descuento_porcentaje = models.SmallIntegerField(
        _(LBL_DET_DESC_PCT),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    det_req_descuento_dinero = models.SmallIntegerField(
        _(LBL_DET_DESC_DIN),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    det_req_vendedor = models.SmallIntegerField(
        _(LBL_DET_VENDEDOR),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    det_req_centro_de_costo = models.SmallIntegerField(
        _(LBL_DET_CC),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    det_req_tercero01 = models.SmallIntegerField(
        _(LBL_DET_TERCERO),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    det_req_observacion = models.SmallIntegerField(
        _(LBL_DET_OBS),
        choices=CabReqTipoDocumentoChoices.choices,
    )
    es_documento_electronico = models.BooleanField(
        _(LBL_ES_ELECTRONICO),
        default=False,
        null=False,
        blank=False,
    )
    tipo_operacion_dian = models.ForeignKey(
        "inventory.DianTiposOperaciones",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tipos_documento_tipo_operacion_dian",
        verbose_name=_("Tipo de operación Dian predeterminado"),
    )
    mostrar_tipo_operacion_dian_en_movimiento = models.BooleanField(
        _("Mostrar tipo de operación DIAN en movimientos"),
        default=False,
        null=False,
        blank=False,
        help_text=_(
            "Si está desactivado, el movimiento no muestra el campo pero "
            "usa el tipo de operación DIAN configurado en este tipo de documento."
        ),
    )
    mostrar_en_accesos_rapidos_facturacion = models.BooleanField(
        _("Mostrar en accesos rápidos de facturación"),
        default=False,
        null=False,
        blank=False,
        help_text=_(
            "Si está activo, el tipo aparece al final de accesos rápidos "
            "del submenú Facturación."
        ),
    )
    mostrar_en_transacciones_facturacion = models.BooleanField(
        _("Mostrar en transacciones de facturación"),
        default=False,
        null=False,
        blank=False,
        help_text=_(
            "Si está activo, el tipo aparece en el submenú Transacciones "
            "de Facturación."
        ),
    )
    motivo_nota_dian = models.ForeignKey(
        "inventory.DianMotivosNotasDC",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tipos_documento_motivo_nota_dian",
        verbose_name=_("Motivo nota Dian predeterminado"),
    )
    modo_interfaz_cxc = models.SmallIntegerField(
        _(LBL_MODO_CXC),
        choices=ModoInterfazCxcChoices.choices,
        default=ModoInterfazCxcChoices.SIN_INTERFAZ,
        null=False,
        blank=False,
    )
    modo_interfaz_cxp = models.SmallIntegerField(
        _(LBL_MODO_CXP),
        choices=ModoInterfazCxpChoices.choices,
        default=ModoInterfazCxpChoices.SIN_INTERFAZ,
        null=False,
        blank=False,
    )
    modo_interfaz_contabilidad = models.SmallIntegerField(
        _(LBL_MODO_CONTABILIDAD),
        choices=ModoInterfazContabilidadChoices.choices,
        default=ModoInterfazContabilidadChoices.SIN_INTERFAZ,
        null=False,
        blank=False,
    )
    kit_generar_consumo = models.BooleanField(
        _("Kit generar consumo"),
        default=False,
        null=False,
        blank=False,
    )
    kit_tipo_documento = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tipos_documento_que_generan_consumo",
        verbose_name=_("Kit tipo documento"),
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _(LBL_TIPO_DE_DOCUMENTO)
        verbose_name_plural = _("tipos de documentos")
        ordering = ["codigo", "descripcion"]
        indexes = [
            models.Index(fields=["codigo"]),
        ]
        db_table = "inp_tipo_documento"

    def __str__(self):
        return f"{self.codigo} - {self.descripcion}  ({self.get_naturaleza_display()})"

    def __repr__(self):
        return (
            f"TipoDocumento(id={self.id}, codigo={self.codigo}, "
            f"descripcion={self.descripcion})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    def es_entrada(self) -> bool:
        """Determina si este tipo de documento representa una entrada de inventario.

        Returns:
            True si la naturaleza es 'E' (Entrada), False en caso contrario.
        """
        return self.naturaleza == NaturalezaChoices.ENTRADA

    def es_salida(self) -> bool:
        """Determina si este tipo de documento representa una salida de inventario.

        Returns:
            True si la naturaleza es 'S' (Salida), False en caso contrario.
        """
        return self.naturaleza == NaturalezaChoices.SALIDA

    def es_traslado(self) -> bool:
        """Determina si este tipo de documento representa un traslado de inventario.

        Returns:
            True si la naturaleza es 'T' (Traslado), False en caso contrario.
        """
        return self.naturaleza == NaturalezaChoices.TRASLADO

    def es_nota_credito_factura_venta(self) -> bool:
        """
        Verifica si el documento es una nota de crédito de factura de venta.
        """
        return self.clase_documento == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(llave="codigo", titulo="Código"),
            ExportarColumnaProp(llave="descripcion", titulo="Descripción"),
            ExportarColumnaProp(
                llave="naturaleza",
                titulo="Naturaleza",
            ),
            ExportarColumnaProp(llave="clase_documento", titulo="Clase documento"),
            ExportarColumnaProp(llave="activo", titulo="Activo"),
            ExportarColumnaProp(
                llave="created_at", titulo=LBL_FECHA_CREACION, es_fecha=True
            ),
            ExportarColumnaProp(
                llave="updated_at", titulo=LBL_FECHA_ACTUALIZACION, es_fecha=True
            ),
            ExportarColumnaProp(
                llave="afecta_inventario",
                titulo=LBL_AFECTA_INV,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="requiere_cantidad",
                titulo=LBL_REQ_CANTIDAD,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="toma_costo_promedio",
                titulo=LBL_TOMA_COSTO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="control_precio_venta",
                titulo=LBL_CTRL_PRECIO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_forma_pago",
                titulo=LBL_CAB_FORMA_PAGO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_tercero",
                titulo=LBL_CAB_TERCERO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_dir_despacho",
                titulo=LBL_CAB_DIR,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_patron_contable",
                titulo=LBL_CAB_PATRON,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_documento_externo",
                titulo=LBL_CAB_DOC_EXT,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_vendedor",
                titulo=LBL_CAB_VENDEDOR,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_inc_bolsa",
                titulo=LBL_CAB_INC_BOLSA,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_propina",
                titulo=LBL_CAB_PROPINA,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_flete",
                titulo=LBL_CAB_FLETE,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_domicilio",
                titulo=LBL_CAB_DOMICILIO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_orden_de_compra",
                titulo=LBL_CAB_OC,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_contrato",
                titulo=LBL_CAB_CONTRATO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_observacion",
                titulo=LBL_CAB_OBS,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="cab_req_operador_crediticio",
                titulo=LBL_CAB_OPERADOR,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_tarifa_iva",
                titulo=LBL_DET_IVA,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_tarifa_impoconsumo",
                titulo=LBL_DET_IMPO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_descuento_porcentaje",
                titulo=LBL_DET_DESC_PCT,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_descuento_dinero",
                titulo=LBL_DET_DESC_DIN,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_vendedor",
                titulo=LBL_DET_VENDEDOR,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_centro_de_costo",
                titulo=LBL_DET_CC,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_tercero01",
                titulo=LBL_DET_TERCERO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="det_req_observacion",
                titulo=LBL_DET_OBS,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo=LBL_FECHA_CREACION,
                ancho_porcentaje=20,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo=LBL_FECHA_ACTUALIZACION,
                ancho_porcentaje=20,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="es_documento_electronico",
                titulo=LBL_ES_ELECTRONICO,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="modo_interfaz_cxc",
                titulo=LBL_MODO_CXC,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="modo_interfaz_cxp",
                titulo=LBL_MODO_CXP,
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="modo_interfaz_contabilidad",
                titulo=LBL_MODO_CONTABILIDAD,
                ancho_porcentaje=12,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="descripcion", titulo="Descripción", tipo=str
            ),
            crear_campo_importar_con_choices(
                llave="naturaleza",
                titulo="Naturaleza",
                tipo=str,
                choices_class=NaturalezaChoices,
            ),
            CampoDescripcionTipoImportar(
                llave="clase_documento", titulo="Clase de documento", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="afecta_inventario", titulo=LBL_AFECTA_INV, tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="requiere_cantidad", titulo=LBL_REQ_CANTIDAD, tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="control_precio_venta", titulo=LBL_CTRL_PRECIO, tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="toma_costo_promedio",
                titulo=LBL_TOMA_COSTO,
                tipo=bool,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_forma_pago",
                titulo=LBL_CAB_FORMA_PAGO,
                tipo=int,
                choices_class=CabReqFormaPagoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_tercero",
                titulo=LBL_CAB_TERCERO,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_dir_despacho",
                titulo=LBL_CAB_DIR,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_patron_contable",
                titulo=LBL_CAB_PATRON,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_documento_externo",
                titulo=LBL_CAB_DOC_EXT,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_vendedor",
                titulo=LBL_CAB_VENDEDOR,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_inc_bolsa",
                titulo=LBL_CAB_INC_BOLSA,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_propina",
                titulo=LBL_CAB_PROPINA,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_flete",
                titulo=LBL_CAB_FLETE,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_domicilio",
                titulo=LBL_CAB_DOMICILIO,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_orden_de_compra",
                titulo=LBL_CAB_OC,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_contrato",
                titulo=LBL_CAB_CONTRATO,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_observacion",
                titulo=LBL_CAB_OBS,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="cab_req_operador_crediticio",
                titulo=LBL_CAB_OPERADOR,
                tipo=int,
                choices_class=CabReqOperadorCrediticioChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_tarifa_iva",
                titulo=LBL_DET_IVA,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_tarifa_impoconsumo",
                titulo=LBL_DET_IMPO,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_descuento_porcentaje",
                titulo=LBL_DET_DESC_PCT,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_descuento_dinero",
                titulo=LBL_DET_DESC_DIN,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_vendedor",
                titulo=LBL_DET_VENDEDOR,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_centro_de_costo",
                titulo=LBL_DET_CC,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_tercero01",
                titulo=LBL_DET_TERCERO,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            crear_campo_importar_con_choices(
                llave="det_req_observacion",
                titulo=LBL_DET_OBS,
                tipo=int,
                choices_class=CabReqTipoDocumentoChoices,
            ),
            CampoDescripcionTipoImportar(
                llave="es_documento_electronico",
                titulo=LBL_ES_ELECTRONICO,
                tipo=bool,
            ),
            crear_campo_importar_con_choices(
                llave="modo_interfaz_cxc",
                titulo=LBL_MODO_CXC,
                tipo=int,
                choices_class=ModoInterfazCxcChoices,
            ),
            crear_campo_importar_con_choices(
                llave="modo_interfaz_cxp",
                titulo=LBL_MODO_CXP,
                tipo=int,
                choices_class=ModoInterfazCxpChoices,
            ),
            crear_campo_importar_con_choices(
                llave="modo_interfaz_contabilidad",
                titulo=LBL_MODO_CONTABILIDAD,
                tipo=int,
                choices_class=ModoInterfazContabilidadChoices,
            ),
        ]


class TipoDocumentoConfiguracionChoices(models.TextChoices):
    DET_SOL_CODIGO_BARRA = "det_sol_codigo_barras", "Detalle sol. código barras"
    COSTO_UNITARIO_A_PARTIR_DE_COSTO_TOTAL = (
        "costo_unitario_a_partir_de_costo_total",
        "Costo unitario a partir de costo total",
    )
    MAXIMO_ITEMS_EN_DOCUMENTO = "maximo_items_en_documento", "Máximo items en documento"
    INHABILITAR_EDICION_DESPUES_DE_IMPRESO = (
        "inhabilitar_edicion_despues_de_impreso",
        "Inhabilitar edición después de impreso",
    )
    DOCUMENTO_ELECTRONICO_ES_DOCUMENTO_EQUIVALENTE_POS = (
        "documento_electronico_es_documento_equivalente_pos",
        "Documento electrónico es documento equivalente POS",
    )
    DOCUMENTO_ELECTRONICO_PARA_CONTINGENCIA = (
        "documento_electronico_para_contingencia",
        "Documento electrónico para contingencia",
    )
    DOCUMENTO_ELECTRONICO_CONTINGENCIA_TIPO_DOC = (
        "documento_electronico_contingencia_tipo_doc",
        "Documento electrónico contingencia tipo doc",
    )
    VALOR_PREDETERMINADO_TERCERO = (
        "valor_predeterminado_tercero",
        "Valor predeterminado tercero",
    )
    VALOR_PREDETERMINADO_VENDEDOR = (
        "valor_predeterminado_vendedor",
        "Valor predeterminado vendedor",
    )
    VALOR_PREDETERMINADO_FORMA_DE_PAGO = (
        "valor_predeterminado_forma_de_pago",
        "Valor predeterminado forma de pago",
    )


@auditlog.register()
class TipoDocumentoConfiguracion(CreateUpdateMixin):
    tipo_documento = models.ForeignKey(
        TipoDocumento,
        on_delete=models.CASCADE,
        verbose_name=_(LBL_TIPO_DE_DOCUMENTO),
        null=False,
        blank=False,
        related_name="configuraciones",
    )
    configuracion = models.CharField(
        max_length=100, choices=TipoDocumentoConfiguracionChoices.choices
    )
    valor_texto = models.CharField(max_length=250, null=True, blank=True)
    valor_numerico = models.IntegerField(null=True, blank=True)
    valor_booleano = models.BooleanField(null=True, blank=True, default=None)
    observacion = models.TextField(null=True, blank=True)

    class Meta:
        app_label = "inventory"
        verbose_name = _("tipo de documento configuración")
        verbose_name_plural = _("tipos de documentos configuración")
        ordering = ["tipo_documento"]
        indexes = [
            models.Index(fields=["tipo_documento"]),
        ]
        db_table = "inp_tipo_documento_configuracion"
        unique_together = (("tipo_documento", "configuracion"),)

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self) -> str:
        return f"{self.tipo_documento.codigo} - {self.configuracion}"

    def __repr__(self):
        return (
            "TipoDocumentoConfiguracion("
            f"tipo_documento={self.tipo_documento.codigo}, "
            f"configuracion={self.configuracion})"
        )

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave=LLAVE_TIPO_DOC_CODIGO,
                titulo=LBL_TIPO_DOCUMENTO,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="configuracion",
                titulo="Configuración",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="valor_texto",
                titulo="Valor texto",
                ancho_porcentaje=15,
            ),
            ExportarColumnaProp(
                llave="valor_numerico", titulo="Valor numérico", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="valor_booleano", titulo="Valor booleano", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="observacion", titulo="Observación", ancho_porcentaje=15
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo=LBL_FECHA_CREACION,
                ancho_porcentaje=15,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo=LBL_FECHA_ACTUALIZACION,
                ancho_porcentaje=15,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_documento_codigo", titulo=LBL_TIPO_DOCUMENTO, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="configuracion", titulo="Configuración", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_texto", titulo="Valor texto", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="valor_numerico", titulo="Valor numérico", tipo=int
            ),
            CampoDescripcionTipoImportar(
                llave="valor_booleano", titulo="Valor booleano", tipo=bool
            ),
            CampoDescripcionTipoImportar(
                llave="observacion", titulo="Observación", tipo=str
            ),
        ]


@auditlog.register()
class TipoDocumentoValorPredeterminado(CreateUpdateMixin):
    tipo_documento = models.OneToOneField(
        TipoDocumento,
        on_delete=models.CASCADE,
        verbose_name=_(LBL_TIPO_DE_DOCUMENTO),
        related_name="valores_predeterminados",
    )
    tercero = models.ForeignKey(
        Tercero,
        on_delete=models.SET_NULL,
        verbose_name=_("tercero"),
        null=True,
        blank=True,
        related_name="terceros",
    )
    vendedor = models.ForeignKey(
        Vendedores,
        on_delete=models.SET_NULL,
        verbose_name=_("vendedor"),
        null=True,
        blank=True,
        related_name="vendedores",
    )
    forma_de_pago = models.ForeignKey(
        "inventory.FormaDePago",
        on_delete=models.SET_NULL,
        verbose_name=_("forma de pago"),
        null=True,
        blank=True,
        related_name="formas_de_pago",
    )
    # patron_contable = models.ForeignKey(
    #     PatronContable,
    #     on_delete=models.SET_NULL,
    #     verbose_name=_("patrón contable"),
    #     null=False,
    #     blank=False,
    # )

    class Meta:
        app_label = "inventory"
        verbose_name = _("tipo de documento valor predeterminado")
        verbose_name_plural = _("tipos de documentos valores predeterminados")
        ordering = ["tipo_documento"]
        indexes = [
            models.Index(fields=["tipo_documento"]),
        ]
        db_table = "inp_tipo_documento_valor_predeterminado"

    def __str__(self):
        return f"{self.tipo_documento.codigo}"

    def __repr__(self):
        return (
            "TipoDocumentoValorPredeterminado("
            f"tipo_documento={self.tipo_documento.codigo})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave=LLAVE_TIPO_DOC_CODIGO,
                titulo=LBL_TIPO_DOCUMENTO,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="tercero.identificacion",
                titulo="Tercero",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="vendedor.identificacion",
                titulo="Vendedor",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="forma_de_pago.descripcion",
                titulo="Forma de pago",
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo=LBL_FECHA_CREACION,
                ancho_porcentaje=10,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo=LBL_FECHA_ACTUALIZACION,
                ancho_porcentaje=10,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_documento_codigo", titulo=LBL_TIPO_DOCUMENTO, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="tercero_identificacion", titulo="Tercero", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="vendedor_identificacion", titulo="Vendedor", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="forma_de_pago_descripcion", titulo="Forma de pago", tipo=str
            ),
        ]


@auditlog.register()
class TipoDocumentoConsecutivo(CreateUpdateMixin):
    tipo_documento = models.ForeignKey(
        TipoDocumento,
        on_delete=models.CASCADE,
        verbose_name=_(LBL_TIPO_DE_DOCUMENTO),
        null=False,
        blank=False,
    )
    bodega = models.ForeignKey(
        Bodega,
        on_delete=models.RESTRICT,
        verbose_name=_("bodega"),
        null=False,
        blank=False,
    )
    consecutivo = models.IntegerField(
        blank=False,
        null=False,
        default=0,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        app_label = "inventory"
        verbose_name = _("tipo de documento consecutivo")
        verbose_name_plural = _("tipos de documentos consecutivos")
        ordering = ["tipo_documento"]
        unique_together = (("tipo_documento", "bodega"),)
        db_table = "inp_tipo_documento_consecutivo"
        indexes = [
            models.Index(fields=["tipo_documento"]),
        ]

    def __str__(self):
        return f"{self.tipo_documento} - {self.bodega}"

    def __repr__(self):
        return (
            "TipoDocumentoConsecutivo("
            f"tipo_documento={self.tipo_documento}, "
            f"bodega={self.bodega})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave=LLAVE_TIPO_DOC_CODIGO,
                titulo=LBL_TIPO_DOCUMENTO,
                ancho_porcentaje=20,
            ),
            ExportarColumnaProp(
                llave="bodega.descripcion", titulo="Bodega", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="consecutivo", titulo="Consecutivo", ancho_porcentaje=20
            ),
            ExportarColumnaProp(
                llave="created_at",
                titulo=LBL_FECHA_CREACION,
                ancho_porcentaje=20,
                es_fecha=True,
            ),
            ExportarColumnaProp(
                llave="updated_at",
                titulo=LBL_FECHA_ACTUALIZACION,
                ancho_porcentaje=20,
                es_fecha=True,
            ),
        ]

    @classmethod
    def obtener_campos_importar(cls) -> List[CampoDescripcionTipoImportar]:
        return [
            CampoDescripcionTipoImportar(
                llave="tipo_documento_codigo", titulo=LBL_TIPO_DOCUMENTO, tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="bodega_descripcion", titulo="Bodega", tipo=str
            ),
            CampoDescripcionTipoImportar(
                llave="consecutivo", titulo="Consecutivo", tipo=int
            ),
        ]
