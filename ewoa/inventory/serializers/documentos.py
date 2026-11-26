from rest_framework import serializers

from ewoa.common.serializers.centro_costo import CentroDeCostoDisplaySerializer
from ewoa.common.serializers.pais import CiudadDisplaySerializer
from ewoa.common.serializers.tercero import TerceroDisplaySerializer
from ewoa.common.serializers.vendedor import VendedorDisplaySerializer
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoExportacion,
    DocumentoItem,
    DocumentoPago,
    DocumentosAdjuntos,
    EstadoEdicionChoices,
    EstadoEnvioChoices,
    EstadoInterfazContabilidadChoices,
    EstadoInterfazCxcChoices,
    EstadoPagoChoices,
    EstadoSeparadoChoices,
    SaldoProducto,
    SaldoProductoLog,
    TmpSaldosVerificacion,
)
from ewoa.inventory.constants.tipo_documento_constants import (
    TipoDocumentoConstants,
)
from ewoa.inventory.models.tipo_documento import NaturalezaChoices
from ewoa.inventory.serializers.bodega import BodegaDisplaySerializer
from ewoa.inventory.serializers.forma_pago import FormaDePagoSerializerDisplaySerializer
from ewoa.inventory.serializers.productos import ProductoDisplaySerializer
from ewoa.inventory.serializers.tasa_impuestos import (
    DianTarifaIncDisplaySerializer,
    DianTarifaIvaDisplaySerializer,
)
from ewoa.inventory.serializers.tipo_documento import (
    TipoDocumentoDocumentoDisplaySerializer,
)
from ewoa.inventory.utils.s3_productos import get_producto_foto_presigned_url


class DocumentoDisplaySerializer(serializers.ModelSerializer):
    class Meta:
        model = Documento
        fields = "id", "tipo_de_documento", "prefijo", "numero_documento"


class DocumentoElectronicoSerializer(serializers.ModelSerializer):
    """
    Serializer para informaci?n electr?nica del documento (write only).
    """

    tiene_documento_xml = serializers.SerializerMethodField()

    tiene_documento_xml = serializers.SerializerMethodField()

    class Meta:
        model = DocumentoElectronico
        fields = "__all__"

    def get_tiene_documento_xml(self, obj) -> bool:
        return bool((obj.documento_xml or "").strip())


class DocumentoElectronicoInformacionSerializer(serializers.ModelSerializer):
    """
    Información electrónica sin exponer el XML completo en JSON.
    """

    tiene_documento_xml = serializers.SerializerMethodField()

    class Meta:
        model = DocumentoElectronico
        exclude = ("documento_xml",)

    def get_tiene_documento_xml(self, obj) -> bool:
        return bool((obj.documento_xml or "").strip())


class DocumentoElectronicoReadSerializer(serializers.ModelSerializer):
    estado_envio_desc = serializers.SerializerMethodField()
    motivo_nota_dian = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True
    )
    tipo_operacion_dian = serializers.IntegerField(
        source="tipo_de_operacion_dian_id", read_only=True, allow_null=True
    )

    class Meta:
        model = DocumentoElectronico
        fields = (
            "estado_envio_desc",
            "estado_envio",
            "motivo_nota_dian",
            "tipo_operacion_dian",
        )

    def get_estado_envio_desc(self, obj):
        if obj.estado_envio is None:
            return None
        return EstadoEnvioChoices(obj.estado_envio).label


class DocumentoSerializer(serializers.ModelSerializer):
    info_electronica = DocumentoElectronicoSerializer(required=False, write_only=True)
    mesa_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        write_only=True,
        help_text="ID de PosSeccionMesa (mapea a la FK `mesa`).",
    )

    class Meta:
        model = Documento
        exclude = ("anio", "mes", "facturacion_qr_public_token")
        read_only_fields = (
            "estado_separado",
            "documento_factura_separado",
        )


class DocumentoPagoReadSerializer(serializers.ModelSerializer):
    documento = DocumentoDisplaySerializer()
    forma_pago = FormaDePagoSerializerDisplaySerializer()

    class Meta:
        model = DocumentoPago
        fields = "__all__"


class DocumentoReadSerializer(serializers.ModelSerializer):
    tipo_de_documento = TipoDocumentoDocumentoDisplaySerializer()
    tercero = TerceroDisplaySerializer()
    operador_crediticio = TerceroDisplaySerializer(allow_null=True)
    despacho_ciudad = CiudadDisplaySerializer()
    forma_de_pago = FormaDePagoSerializerDisplaySerializer()
    vendedor = VendedorDisplaySerializer()
    estado_edicion_desc = serializers.SerializerMethodField()
    estado_pago_desc = serializers.SerializerMethodField()
    estado_separado_desc = serializers.SerializerMethodField()
    documento_factura_separado_display = serializers.SerializerMethodField()
    estado_interfaz_cxc_desc = serializers.SerializerMethodField()
    estado_interfaz_contabilidad_desc = serializers.SerializerMethodField()
    modo_interfaz_contabilidad = serializers.SerializerMethodField()
    pagos = serializers.SerializerMethodField()
    info_electronica = serializers.SerializerMethodField()
    mesa_desc = serializers.SerializerMethodField()
    propina_factura_origen_nc = serializers.SerializerMethodField()
    total_documento_cobrado = serializers.SerializerMethodField()

    class Meta:
        model = Documento
        exclude = ("anio", "mes", "facturacion_qr_public_token")

    def get_estado_edicion_desc(self, obj):
        """
        Obtener la descripci?n del estado de edici?n.
        """
        if obj.estado_edicion is None:
            return None
        return EstadoEdicionChoices(obj.estado_edicion).label

    def get_estado_pago_desc(self, obj):
        """
        Obtener la descripci?n del estado de pago.
        """
        if obj.estado_pago is None:
            return None
        return EstadoPagoChoices(obj.estado_pago).label

    def get_estado_separado_desc(self, obj):
        if not TipoDocumentoConstants.es_clase_separado(
            obj.tipo_de_documento.clase_documento
        ):
            return None
        if obj.estado_separado is None:
            return EstadoSeparadoChoices.ACTIVO.label
        return EstadoSeparadoChoices(obj.estado_separado).label

    def get_documento_factura_separado_display(self, obj):
        if not obj.documento_factura_separado_id:
            return None
        factura = getattr(obj, "documento_factura_separado", None)
        if factura is None:
            factura = Documento.objects.filter(
                pk=obj.documento_factura_separado_id
            ).select_related("tipo_de_documento").first()
        if not factura:
            return None
        prefijo = (factura.prefijo or "").strip()
        numero = factura.numero_documento
        tipo = ""
        if factura.tipo_de_documento_id and factura.tipo_de_documento:
            tipo = (factura.tipo_de_documento.descripcion or "").strip()
        cuerpo = f"{prefijo}-{numero}" if prefijo else str(numero)
        if tipo:
            return f"{tipo} {cuerpo}".strip()
        return cuerpo

    def get_estado_interfaz_cxc_desc(self, obj):
        if obj.estado_interfaz_cxc is None:
            return None
        return EstadoInterfazCxcChoices(obj.estado_interfaz_cxc).label

    def get_estado_interfaz_contabilidad_desc(self, obj):
        if obj.estado_interfaz_contabilidad is None:
            return None
        return EstadoInterfazContabilidadChoices(obj.estado_interfaz_contabilidad).label

    def get_modo_interfaz_contabilidad(self, obj):
        from ewoa.inventory.utils.interfaz_contabilidad import (
            modo_interfaz_contabilidad_efectivo,
        )

        return modo_interfaz_contabilidad_efectivo(obj)

    def get_info_electronica(self, obj):
        """
        Obtener la informaci?n electr?nica del documento usando datos prefetched.
        """
        if obj.es_documento_electronico():
            # `.first()` ignora el prefetch y dispara una consulta extra por documento.
            electronico = next(iter(obj.documentos_electronicos.all()), None)
            if electronico:
                return DocumentoElectronicoReadSerializer(electronico).data
            return {
                "estado_envio": EstadoEnvioChoices.SIN_ENVIAR,
                "estado_envio_desc": EstadoEnvioChoices(
                    EstadoEnvioChoices.SIN_ENVIAR
                ).label,
            }
        return None

    def get_pagos(self, obj):
        """Pagos del documento si est?

        pagado (cabecera o detalle).
        """
        if not obj.es_pagado():
            return None
        pagos = list(obj.documentos_pagos.all())
        if pagos:
            return DocumentoPagoReadSerializer(pagos, many=True).data
        return None

    def get_mesa_desc(self, obj):
        if not obj.mesa:
            return None
        return obj.mesa.descripcion

    def get_propina_factura_origen_nc(self, obj):
        from ewoa.inventory.services.documento_item_services import (
            DocumentoItemService,
        )

        if not obj.factura_origen_id:
            return None
        clase = obj.tipo_de_documento.clase_documento
        if clase != TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            return None
        return DocumentoItemService.propina_factura_origen_para_nc_total(obj)

    def get_total_documento_cobrado(self, obj):
        from ewoa.pos.services.facturas_detalladas_pos_service import (
            FacturasDetalladasPosService,
        )

        return FacturasDetalladasPosService._total_documento_cobrado(obj)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Diseno B / pago multiple: a veces la forma queda solo en documentos_pagos.
        if data.get("forma_de_pago"):
            return data
        # Usar prefetch (`documentos_pagos__forma_pago`); no reconsultar.
        pagos = list(instance.documentos_pagos.all())
        if not pagos:
            return data
        from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian

        elegido = None
        primer_forma = None
        for pago in pagos:
            forma = pago.forma_pago
            if not forma or not pago.forma_pago_id:
                continue
            if primer_forma is None:
                primer_forma = forma
            if (
                forma.activo
                and forma.metodo_pago_dian == ValoresMetodoDePagoDian.CREDITO
            ):
                elegido = forma
                break
        if elegido is None:
            elegido = primer_forma
        if elegido is not None:
            data["forma_de_pago"] = FormaDePagoSerializerDisplaySerializer(elegido).data
        return data


class DocumentoItemSerializer(serializers.ModelSerializer):

    class Meta:
        model = DocumentoItem
        fields = "__all__"

    def validate(self, attrs):
        """
        Validar unicidad de documento y numero_item excluyendo la instancia actual.
        """
        documento = attrs.get(
            "documento", self.instance.documento if self.instance else None
        )
        numero_item = attrs.get(
            "numero_item", self.instance.numero_item if self.instance else None
        )

        if documento and numero_item is not None:
            # Verificar si existe otro item con la misma combinaci?n
            queryset = DocumentoItem.objects.filter(
                documento=documento, numero_item=numero_item
            )

            # Si estamos actualizando, excluir la instancia actual
            if self.instance:
                queryset = queryset.exclude(id=self.instance.id)

            if queryset.exists():
                raise serializers.ValidationError(
                    {
                        "non_field_errors": [
                            (
                                "Los campos documento, numero_item deben formar "
                                "un conjunto único."
                            )
                        ]
                    }
                )

        return attrs


class DocumentoItemReadSerializer(serializers.ModelSerializer):
    bodega = BodegaDisplaySerializer()
    producto = ProductoDisplaySerializer()
    producto_codigo = serializers.SerializerMethodField()
    producto_descripcion = serializers.SerializerMethodField()
    producto_foto_url = serializers.SerializerMethodField()
    centro_costo = CentroDeCostoDisplaySerializer()
    tercero = TerceroDisplaySerializer()
    impuesto_iva = DianTarifaIvaDisplaySerializer()
    impuesto_inc = DianTarifaIncDisplaySerializer()
    bodega_destino = BodegaDisplaySerializer()
    documento = DocumentoDisplaySerializer()
    totales_documento = serializers.SerializerMethodField()
    comandado = serializers.SerializerMethodField()

    class Meta:
        model = DocumentoItem
        fields = "__all__"

    def get_comandado(self, obj):
        """
        True si el ?tem fue enviado a KDS (anotaci?n _comandado del queryset).
        """
        return getattr(obj, "_comandado", False)

    def get_producto_codigo(self, obj):
        """
        Obtener el c?digo del producto.
        """
        return obj.producto.codigo if obj.producto else None

    def get_producto_descripcion(self, obj):
        """
        Obtener la descripci?n del producto.
        """
        return obj.producto.descripcion if obj.producto else None

    def get_producto_foto_url(self, obj):
        """
        URL presignada de la foto del producto (para UI de selección de ítems).
        """
        if not obj.producto:
            return None
        return get_producto_foto_presigned_url(getattr(obj.producto, "foto", None))

    def get_totales_documento(self, obj):
        """
        Obtener los totales del documento.
        """
        totales_ctx = self.context.get("totales_documento")
        if isinstance(totales_ctx, dict):
            return totales_ctx
        from ewoa.inventory.services.documento_item_services import (
            DocumentoItemService,
        )

        doc = obj.documento
        return {
            "tot_descuento": doc.tot_descuento,
            "tot_valor_iva": doc.tot_valor_iva,
            "tot_valor_inc": doc.tot_valor_inc,
            "tot_valor_ibua": doc.tot_valor_ibua,
            "tot_valor_icui": doc.tot_valor_icui,
            "tot_gran_total": doc.tot_gran_total,
            "cantidad_de_bolsas": doc.cantidad_de_bolsas,
            "valor_unitario_bolsa": doc.valor_unitario_bolsa,
            "valor_total_bolsas": doc.valor_total_bolsas,
            "propina_factura_origen_nc": (
                DocumentoItemService.propina_factura_origen_para_nc_total(doc)
            ),
        }


class SaldoProductoSerializer(serializers.ModelSerializer):
    # bodega = BodegaDisplaySerializer()
    # producto = ProductoDisplaySerializer()

    class Meta:
        model = SaldoProducto
        fields = "__all__"


class DocumentoPagoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentoPago
        fields = "__all__"


class _EntradaSerializer(serializers.Serializer):
    """
    Serializers solo de validación (sin persistencia directa).
    """

    def create(self, validated_data):
        return validated_data

    def update(self, instance, validated_data):
        return instance


class PagoItemSerializer(_EntradaSerializer):
    """
    Serializer para un item de pago en la lista de pagos.
    """

    forma_pago = serializers.IntegerField(required=True)
    valor_pago = serializers.DecimalField(
        max_digits=20, decimal_places=6, required=True, min_value=0
    )
    valor_recibido = serializers.DecimalField(
        max_digits=20, decimal_places=6, required=False, allow_null=True, min_value=0
    )
    valor_cambio = serializers.DecimalField(
        max_digits=20, decimal_places=6, required=False, allow_null=True, min_value=0
    )
    propina = serializers.DecimalField(
        max_digits=20,
        decimal_places=6,
        required=False,
        allow_null=True,
        min_value=0,
        default=0,
    )
    es_domicilio = serializers.BooleanField(required=False, default=False)


class DomicilioPagoSerializer(_EntradaSerializer):
    """Domicilio al pagar.

    Formato nuevo (tipo bolsas — preferido):   activo, nombre, telefono, direccion,
    domiciliario_id, observacion, monto   → el monto se suma a tot_gran_total del
    documento.

    Formato legacy (pago aparte):   forma_pago, valor [, es_domicilio]   → crea
    DocumentoPago con es_domicilio=True (no suma a tot_gran_total).
    """

    # Nuevo (sin default para no contaminar el payload legacy tras is_valid)
    activo = serializers.BooleanField(required=False)
    nombre = serializers.CharField(required=False, allow_blank=True, max_length=250)
    telefono = serializers.CharField(required=False, allow_blank=True, max_length=100)
    direccion = serializers.CharField(required=False, allow_blank=True)
    domiciliario_id = serializers.IntegerField(required=False, allow_null=True)
    observacion = serializers.CharField(required=False, allow_blank=True)
    monto = serializers.DecimalField(
        max_digits=20,
        decimal_places=6,
        required=False,
        allow_null=True,
        min_value=0,
    )
    # Legacy
    forma_pago = serializers.IntegerField(required=False)
    valor = serializers.DecimalField(
        max_digits=20,
        decimal_places=6,
        required=False,
        allow_null=True,
        min_value=0,
    )
    es_domicilio = serializers.BooleanField(required=False)

    def validate(self, attrs):
        nuevos = (
            "activo",
            "monto",
            "nombre",
            "telefono",
            "direccion",
            "observacion",
            "domiciliario_id",
        )
        es_legacy = (
            attrs.get("forma_pago") is not None or attrs.get("valor") is not None
        )
        es_nuevo = any(k in attrs for k in nuevos)
        if es_legacy and es_nuevo:
            raise serializers.ValidationError(
                "Envíe solo formato nuevo (monto/activo) o solo legacy "
                "(forma_pago/valor), no ambos."
            )
        if es_legacy and not es_nuevo:
            return {
                k: attrs[k]
                for k in ("forma_pago", "valor", "es_domicilio")
                if k in attrs
            }
        if es_nuevo:
            attrs.setdefault("activo", False)
            if attrs.get("monto") is None:
                attrs["monto"] = 0
        return attrs


class PagarDocumentoSerializer(_EntradaSerializer):
    """
    Serializer para el request de pagar documento.
    """

    pagos = PagoItemSerializer(many=True, required=True)
    domicilio = DomicilioPagoSerializer(required=False, allow_null=True)
    imprimir = serializers.BooleanField(required=False, default=False)


class DocumentoAdjuntoSerializer(serializers.ModelSerializer):
    """
    Serializer para crear/actualizar adjuntos.
    """

    class Meta:
        model = DocumentosAdjuntos
        fields = ["titulo", "observaciones"]


class DocumentoAdjuntoReadSerializer(serializers.ModelSerializer):
    """
    Serializer para leer adjuntos con informaci?n completa.
    """

    usuario = serializers.SerializerMethodField()

    class Meta:
        model = DocumentosAdjuntos
        fields = "__all__"

    def get_usuario(self, obj):
        """
        Retornar username del usuario.
        """
        return obj.usuario.username if obj.usuario else None


class SaldoProductoLogSerializer(serializers.ModelSerializer):
    documento_item = DocumentoItemSerializer()
    documento = DocumentoDisplaySerializer()
    producto = ProductoDisplaySerializer()
    bodega = BodegaDisplaySerializer()
    bodega_destino = BodegaDisplaySerializer()

    class Meta:
        model = SaldoProductoLog
        fields = "__all__"


class TmpSaldosVerificacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TmpSaldosVerificacion
        fields = "__all__"


class DocumentoExportacionSerializer(serializers.ModelSerializer):
    """
    Serializer para informaci?n de exportaci?n del documento.
    """

    class Meta:
        model = DocumentoExportacion
        fields = "__all__"


class DocumentoMovimientoSerializer(  # pylint: disable=too-many-public-methods
    serializers.ModelSerializer
):
    """
    Serializer para consulta de movimientos de documentos de inventario.
    """

    documento_id = serializers.SerializerMethodField()
    tipo_de_documento = serializers.SerializerMethodField()
    tipo_de_documento_desc = serializers.SerializerMethodField()
    tipo_de_documento_naturaleza_desc = serializers.SerializerMethodField()
    prefijo = serializers.SerializerMethodField()
    numero_documento = serializers.SerializerMethodField()
    fecha = serializers.SerializerMethodField()
    tercero = serializers.SerializerMethodField()
    tercero_nit = serializers.SerializerMethodField()
    tercero_desc = serializers.SerializerMethodField()
    forma_de_pago = serializers.SerializerMethodField()
    forma_de_pago_desc = serializers.SerializerMethodField()
    vendedor = serializers.SerializerMethodField()
    vendedor_desc = serializers.SerializerMethodField()
    anulado = serializers.SerializerMethodField()
    usuario_desc = serializers.SerializerMethodField()
    item_id = serializers.IntegerField(source="id", read_only=True)
    bodega_desc = serializers.CharField(source="bodega.descripcion", read_only=True)
    producto_desc = serializers.CharField(source="producto.descripcion", read_only=True)
    producto_referencia = serializers.CharField(
        source="producto.referencia", read_only=True, allow_null=True
    )
    producto_grupo = serializers.SerializerMethodField()
    producto_grupo_desc = serializers.SerializerMethodField()
    producto_tipo_inventario = serializers.SerializerMethodField()
    producto_tipo_inventario_desc = serializers.SerializerMethodField()
    impuesto_iva_porcentaje = serializers.SerializerMethodField()
    impuesto_inc_porcentaje = serializers.SerializerMethodField()
    descuento_porcentaje = serializers.SerializerMethodField()
    descuento_valor = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    bodega_destino = serializers.SerializerMethodField()
    bodega_destino_desc = serializers.SerializerMethodField()

    class Meta:
        model = DocumentoItem
        fields = [
            "documento_id",
            "tipo_de_documento",
            "tipo_de_documento_desc",
            "tipo_de_documento_naturaleza_desc",
            "prefijo",
            "numero_documento",
            "fecha",
            "tercero",
            "tercero_nit",
            "tercero_desc",
            "forma_de_pago",
            "forma_de_pago_desc",
            "vendedor",
            "vendedor_desc",
            "anulado",
            "usuario_desc",
            "item_id",
            "numero_item",
            "bodega",
            "bodega_desc",
            "producto",
            "producto_desc",
            "producto_referencia",
            "producto_grupo",
            "producto_grupo_desc",
            "producto_tipo_inventario",
            "producto_tipo_inventario_desc",
            "cantidad",
            "costo_unitario",
            "costo_total",
            "precio_unitario",
            "precio_total",
            "impuesto_iva",
            "impuesto_iva_porcentaje",
            "impuesto_inc",
            "impuesto_inc_porcentaje",
            "descuento_porcentaje",
            "descuento_valor",
            "bodega_destino",
            "bodega_destino_desc",
            "tot_valor_iva",
            "tot_valor_inc",
            "tot_descuento",
            "tot_gran_total",
        ]

    def get_documento_id(self, obj):
        """
        Obtener ID del documento.
        """
        return obj.documento.id

    def get_tipo_de_documento(self, obj):
        """
        Obtener ID del tipo de documento.
        """
        return obj.documento.tipo_de_documento.id

    def get_tipo_de_documento_desc(self, obj):
        """
        Obtener descripci?n del tipo de documento.
        """
        return obj.documento.tipo_de_documento.descripcion

    def get_tipo_de_documento_naturaleza_desc(self, obj):
        """
        Obtener descripci?n de la naturaleza del tipo de documento.
        """
        naturaleza_desc = dict(NaturalezaChoices.choices).get(
            obj.documento.tipo_de_documento.naturaleza,
            obj.documento.tipo_de_documento.naturaleza,
        )
        return naturaleza_desc

    def get_prefijo(self, obj):
        """
        Obtener prefijo del documento.
        """
        return obj.documento.prefijo

    def get_numero_documento(self, obj):
        """
        Obtener n?mero del documento.
        """
        return obj.documento.numero_documento

    def get_fecha(self, obj):
        """
        Obtener fecha del documento en formato ISO.
        """
        return obj.documento.fecha.isoformat() if obj.documento.fecha else None

    def get_tercero(self, obj):
        """
        Obtener ID del tercero.
        """
        return obj.documento.tercero.id if obj.documento.tercero else None

    def get_tercero_nit(self, obj):
        """
        Obtener NIT del tercero.
        """
        return obj.documento.tercero.identificacion if obj.documento.tercero else None

    def get_tercero_desc(self, obj):
        """
        Obtener nombre del tercero.
        """
        return (
            obj.documento.tercero.nombre_persona_o_empresa
            if obj.documento.tercero
            else None
        )

    def get_forma_de_pago(self, obj):
        """
        Obtener ID de la forma de pago.
        """
        return obj.documento.forma_de_pago.id if obj.documento.forma_de_pago else None

    def get_forma_de_pago_desc(self, obj):
        """
        Obtener descripci?n de la forma de pago.
        """
        return (
            obj.documento.forma_de_pago.descripcion
            if obj.documento.forma_de_pago
            else None
        )

    def get_vendedor(self, obj):
        """
        Obtener ID del vendedor.
        """
        return obj.documento.vendedor.id if obj.documento.vendedor else None

    def get_vendedor_desc(self, obj):
        """
        Obtener nombre del vendedor.
        """
        return obj.documento.vendedor.nombre if obj.documento.vendedor else None

    def get_anulado(self, obj):
        """
        Obtener estado de anulado del documento.
        """
        return obj.documento.anulado

    def get_usuario_desc(self, obj):
        """
        Obtener username del usuario.
        """
        return obj.documento.usuario.username if obj.documento.usuario else None

    def get_producto_grupo(self, obj):
        """
        Obtener ID del grupo del producto.
        """
        return obj.producto.grupo.id if obj.producto and obj.producto.grupo else None

    def get_producto_grupo_desc(self, obj):
        """
        Obtener descripci?n del grupo del producto.
        """
        return (
            obj.producto.grupo.descripcion
            if obj.producto and obj.producto.grupo
            else None
        )

    def get_producto_tipo_inventario(self, obj):
        """
        Obtener ID del tipo de inventario del producto.
        """
        return (
            obj.producto.tipo_inventario.id
            if obj.producto and obj.producto.tipo_inventario
            else None
        )

    def get_producto_tipo_inventario_desc(self, obj):
        """
        Obtener descripci?n del tipo de inventario del producto.
        """
        return (
            obj.producto.tipo_inventario.descripcion
            if obj.producto and obj.producto.tipo_inventario
            else None
        )

    def get_impuesto_iva_porcentaje(self, obj):
        """
        Obtener porcentaje de IVA.
        """
        return obj.impuesto_iva_porcentaje if obj.impuesto_iva_porcentaje else None

    def get_impuesto_inc_porcentaje(self, obj):
        """
        Obtener porcentaje de INC.
        """
        return obj.impuesto_inc_porcentaje if obj.impuesto_inc_porcentaje else None

    def get_descuento_porcentaje(self, obj):
        """
        Obtener porcentaje de descuento.
        """
        return obj.descuento_porcentaje if obj.descuento_porcentaje else None

    def get_bodega_destino(self, obj):
        """
        Obtener ID de la bodega destino.
        """
        return obj.bodega_destino.id if obj.bodega_destino else None

    def get_bodega_destino_desc(self, obj):
        """
        Obtener descripci?n de la bodega destino.
        """
        return obj.bodega_destino.descripcion if obj.bodega_destino else None
