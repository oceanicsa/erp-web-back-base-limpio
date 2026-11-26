from decimal import Decimal
from typing import Any, Dict, Type

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from rest_framework import serializers

from ewoa.core.models.mixins import ModeloImportableExportable
from ewoa.importer.campos_defaults import normalizar_campos_para_create
from ewoa.importer.fk_resolve import resolve_by_descripcion
from ewoa.importer.utils import ForeignKeyTables, load_foreign_key
from ewoa.importer.validacion_importacion import normalizar_tarifa_inc_importacion
from ewoa.inventory.models import FormaDePago, TipoDocumento
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoEdicionChoices,
    OrigenChoices,
)
from ewoa.inventory.models.forma_pago import FormaDePagoPlazo
from ewoa.inventory.models.medio_pago import MedioDePago
from ewoa.inventory.models.productos import KitComponente, Producto
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tasa_impuestos import DianTiposImpuestoLicorTipo
from ewoa.inventory.models.tipo_documento import (
    NaturalezaChoices,
    TipoDocumentoConsecutivo,
)

from ..models import ImportModelInterface

User = get_user_model()


class ImportInventoryProductDocumentDetailSerializer(serializers.ModelSerializer):
    pass


class ImportarInventoryBodega(ImportModelInterface):
    descripcion = models.CharField(max_length=250, unique=True)
    prefijo = models.CharField(max_length=10, blank=True, null=True)
    ciudad_descripcion = models.CharField(max_length=250, blank=True, null=True)
    centro_costo_descripcion = models.CharField(max_length=250, blank=True, null=True)
    telefono = models.CharField(blank=True, null=True)
    direccion = models.CharField(blank=True, null=True)
    maneja_existencias = models.BooleanField(default=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarInventoryBodega({self.descripcion} - {self.prefijo})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Bodega

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "ciudad": load_foreign_key(
                ForeignKeyTables.CoreCiudad,
                self.ciudad_descripcion,
                required=False,
            ),
            "centro_costo": load_foreign_key(
                ForeignKeyTables.CoreCostCenter,
                self.centro_costo_descripcion,
                required=False,
            ),
            "prefijo": self.prefijo,
            "descripcion": self.descripcion,
            "telefono": self.telefono,
            "direccion": self.direccion,
            "maneja_existencias": self.maneja_existencias,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(
            prefijo=self.prefijo,
            descripcion=self.descripcion,
        )


class ImportarInventoryFormaDePago(ImportModelInterface):

    descripcion = models.CharField(max_length=100, unique=True)
    solicitar_numero_autorizacion = models.BooleanField(
        default=False, blank=True, null=True
    )
    para_compras = models.BooleanField(default=False, blank=True, null=True)
    para_ventas = models.BooleanField(default=False, blank=True, null=True)
    es_efectivo = models.BooleanField(default=False, blank=True, null=True)
    medio_pago_dian_codigo = models.CharField(max_length=100, blank=True, null=True)
    metodo_pago_dian = models.SmallIntegerField(default=0)
    plazos_dias_valor = models.PositiveSmallIntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(999)],
        blank=True,
        null=True,
    )
    codigo_externo = models.CharField(max_length=250, blank=True, null=True)

    class Meta:
        app_label = "importer"

    def save(self, *args, **kwargs):
        for campo_bool in (
            "solicitar_numero_autorizacion",
            "para_compras",
            "para_ventas",
            "es_efectivo",
        ):
            if getattr(self, campo_bool) is None:
                setattr(self, campo_bool, False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"ImportarInventoryFormaDePago({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return FormaDePago

    def load_instance(self) -> models.Model:
        return self.destination_model().objects.get(descripcion=self.descripcion)

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        campos = {
            "descripcion": self.descripcion,
            # solicitar_numero_autorizacion siempre tiene un valor (False por defecto si es None)
            "solicitar_numero_autorizacion": (
                self.solicitar_numero_autorizacion
                if self.solicitar_numero_autorizacion is not None
                else False
            ),
            "para_compras": (
                self.para_compras if self.para_compras is not None else False
            ),
            "para_ventas": (
                self.para_ventas if self.para_ventas is not None else False
            ),
            "es_efectivo": (
                self.es_efectivo if self.es_efectivo is not None else False
            ),
            "medio_pago_dian": load_foreign_key(
                ForeignKeyTables.CoreMedioPagoDian,
                self.medio_pago_dian_codigo,
                required=False,
            ),
            "metodo_pago_dian": self.metodo_pago_dian,
        }

        # Solo incluir codigo_externo si tiene un valor (es opcional)
        if self.codigo_externo and str(self.codigo_externo).strip():
            campos["codigo_externo"] = self.codigo_externo

        return campos

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        try:
            destination_instance = self.load_instance()
            # Si encontramos una instancia existente, siempre es un error
            raise self.FoundExistingInstance(f"Ya existe: {destination_instance}")
        except ObjectDoesNotExist:
            # Solo crear si no existe
            # Validar metodo_pago_dian antes de obtener campos
            from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian

            metodo_pago = self.metodo_pago_dian
            valores_permitidos = [
                choice[0] for choice in ValoresMetodoDePagoDian.choices
            ]
            if metodo_pago not in valores_permitidos:
                raise ValueError(
                    f"El valor '{metodo_pago}' no es válido para el campo 'metodo_pago_dian'. "
                    f"Los valores permitidos son: {', '.join(map(str, valores_permitidos))} "
                    f"(0=Sin Definir, 1=Contado, 2=Crédito)"
                )

            campos = self.obtener_campos_con_valor()

            # Validar que los campos requeridos no estén vacíos
            for key, value in campos.items():
                if key == "descripcion" and (not value or str(value).strip() == ""):
                    raise ValueError(
                        f"El campo '{key}' es requerido y no puede estar vacío"
                    )

            # Crear la forma de pago dentro de una transacción
            with transaction.atomic():
                destination_instance = self.destination_model().objects.create(**campos)
                destination_instance.save()

                # Obtener el valor de plazos_dias_valor (default 0 si es None)
                # Asegurar que sea un entero (debe venir ya convertido desde _parse_type)
                if self.plazos_dias_valor is not None:
                    # Si no es un entero, intentar convertir (si falla, el error se mostrará en Excel)
                    if not isinstance(self.plazos_dias_valor, int):
                        plazo_dias = int(self.plazos_dias_valor)
                    else:
                        plazo_dias = self.plazos_dias_valor
                else:
                    plazo_dias = 0

                # Crear el detalle FormaDePagoPlazo
                # Si plazo_dias es 0 o menor, usar 1 como mínimo ya que PositiveSmallIntegerField
                # no acepta 0 según los tests del modelo
                plazo_final = max(1, plazo_dias)

                FormaDePagoPlazo.objects.create(
                    forma_de_pago=destination_instance,
                    plazo=plazo_final,
                    porcentaje_valor=Decimal("100.00"),
                    porcentaje_iva=Decimal("100.00"),
                )
        except self.FoundExistingInstance:
            # Re-raise FoundExistingInstance
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()


class ImportarInventoryMedioDePago(ImportModelInterface):
    codigo = models.CharField(max_length=20, unique=True)
    descripcion = models.CharField(max_length=250, unique=True)
    contado = models.BooleanField(default=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarInventoryMedioDePago({self.codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return MedioDePago

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
            "contado": self.contado,
        }


class ImportarInventoryTipoDocumento(ImportModelInterface):
    codigo = models.CharField(max_length=20, unique=True)
    descripcion = models.CharField(max_length=250, unique=True)
    naturaleza = models.CharField(max_length=1, choices=NaturalezaChoices.choices)
    clase_documento = models.SmallIntegerField(default=10)
    afecta_inventario = models.BooleanField(default=True)
    requiere_cantidad = models.BooleanField(default=True)
    control_precio_venta = models.BooleanField(default=False)
    cab_req_forma_pago = models.SmallIntegerField(default=0)
    cab_req_tercero = models.SmallIntegerField(default=0)
    cab_req_dir_despacho = models.SmallIntegerField(default=0)
    cab_req_patron_contable = models.SmallIntegerField(default=0)
    cab_req_documento_externo = models.SmallIntegerField(default=0)
    cab_req_vendedor = models.SmallIntegerField(default=0)
    cab_req_inc_bolsa = models.SmallIntegerField(default=0)
    cab_req_flete = models.SmallIntegerField(default=0)
    cab_req_orden_de_compra = models.SmallIntegerField(default=0)
    cab_req_contrato = models.SmallIntegerField(default=0)
    cab_req_observacion = models.SmallIntegerField(default=0)
    cab_req_operador_crediticio = models.SmallIntegerField(default=0)
    det_req_tarifa_iva = models.SmallIntegerField(default=0)
    det_req_tarifa_impoconsumo = models.SmallIntegerField(default=0)
    det_req_descuento_porcentaje = models.SmallIntegerField(default=0)
    det_req_descuento_dinero = models.SmallIntegerField(default=0)
    det_req_vendedor = models.SmallIntegerField(default=0)
    det_req_centro_de_costo = models.SmallIntegerField(default=0)
    det_req_tercero01 = models.SmallIntegerField(default=0)
    det_req_observacion = models.SmallIntegerField(default=0)
    toma_costo_promedio = models.BooleanField(default=True)
    es_documento_electronico = models.BooleanField(default=False)
    modo_interfaz_cxc = models.SmallIntegerField(default=0)
    modo_interfaz_cxp = models.SmallIntegerField(default=0)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarInventoryTipoDocumento({self.codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return TipoDocumento

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return {
            "codigo": codigo_efectivo_desde_staging(self.codigo),
            "descripcion": self.descripcion,
            "naturaleza": self.naturaleza,
            "clase_documento": self.clase_documento,
            "afecta_inventario": self.afecta_inventario,
            "requiere_cantidad": self.requiere_cantidad,
            "control_precio_venta": self.control_precio_venta,
            "cab_req_forma_pago": self.cab_req_forma_pago,
            "cab_req_tercero": self.cab_req_tercero,
            "cab_req_dir_despacho": self.cab_req_dir_despacho,
            "cab_req_patron_contable": self.cab_req_patron_contable,
            "cab_req_documento_externo": self.cab_req_documento_externo,
            "cab_req_vendedor": self.cab_req_vendedor,
            "cab_req_inc_bolsa": self.cab_req_inc_bolsa,
            "cab_req_flete": self.cab_req_flete,
            "cab_req_orden_de_compra": self.cab_req_orden_de_compra,
            "cab_req_contrato": self.cab_req_contrato,
            "cab_req_observacion": self.cab_req_observacion,
            "cab_req_operador_crediticio": self.cab_req_operador_crediticio,
            "det_req_tarifa_iva": self.det_req_tarifa_iva,
            "det_req_tarifa_impoconsumo": self.det_req_tarifa_impoconsumo,
            "det_req_descuento_porcentaje": self.det_req_descuento_porcentaje,
            "det_req_descuento_dinero": self.det_req_descuento_dinero,
            "det_req_vendedor": self.det_req_vendedor,
            "det_req_centro_de_costo": self.det_req_centro_de_costo,
            "det_req_tercero01": self.det_req_tercero01,
            "det_req_observacion": self.det_req_observacion,
            "toma_costo_promedio": self.toma_costo_promedio,
            "es_documento_electronico": getattr(
                self, "es_documento_electronico", False
            ),
            "modo_interfaz_cxc": getattr(self, "modo_interfaz_cxc", 0),
            "modo_interfaz_cxp": getattr(self, "modo_interfaz_cxp", 0),
        }

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        """
        Sobrescribe add_or_create para usar el servicio con todas las validaciones.
        """
        from ewoa.inventory.errors.errores_tipo_documento import (
            TipoDocumentoAlreadyExistsError,
            TipoDocumentoCreateError,
            TipoDocumentoDuplicateError,
            TipoDocumentoPermissionError,
            TipoDocumentoRequiredFieldError,
            TipoDocumentoValidationError,
        )
        from ewoa.inventory.serializers.tipo_documento import TipoDocumentoSerializer
        from ewoa.inventory.services.tipo_documento_services import TipoDocumentoService

        try:
            destination_instance = self.load_instance()
            # Si encontramos una instancia existente, siempre es un error
            raise self.FoundExistingInstance(
                f"Ya existe un registro con descripción '{self.descripcion}': "
                f"{destination_instance}."
            )
        except ObjectDoesNotExist:
            # Solo crear si no existe
            from ewoa.importer.codigo_auto import asegurar_codigo_en_campos

            campos = self.obtener_campos_con_valor()
            asegurar_codigo_en_campos(self.destination_model(), campos)

            # Validar que los campos requeridos no estén vacíos
            for key, value in campos.items():
                if key == "descripcion" and (not value or str(value).strip() == ""):
                    raise ValueError(
                        f"El campo '{key}' es requerido y no puede estar vacío"
                    )

            # Obtener un usuario para el servicio (primer superusuario o primer usuario activo)
            user = User.objects.filter(is_superuser=True).first()
            if not user:
                user = User.objects.filter(is_active=True).first()
            if not user:
                raise ValueError(
                    "No se encontró un usuario válido para realizar la importación"
                )

            # Crear serializer con los datos
            serializer = TipoDocumentoSerializer(data=campos)

            # Usar el servicio para crear con todas las validaciones
            try:
                with transaction.atomic():
                    TipoDocumentoService.create_tipo_documento(user, serializer)
            except (
                TipoDocumentoPermissionError,
                TipoDocumentoRequiredFieldError,
                TipoDocumentoAlreadyExistsError,
                TipoDocumentoValidationError,
                TipoDocumentoCreateError,
                TipoDocumentoDuplicateError,
            ) as e:
                # Convertir excepciones del servicio a ValueError para el sistema de importación
                error_detail = e.detail if hasattr(e, "detail") else {}
                campo_error = None
                mensaje = str(e)

                if isinstance(error_detail, dict):
                    # Extraer el mensaje de error más relevante y el campo
                    errors = error_detail.get("errors", [])
                    if errors and isinstance(errors, list) and len(errors) > 0:
                        error_info = errors[0]
                        mensaje = error_info.get("message", str(e))
                    else:
                        mensaje = error_detail.get("message", str(e))

                raise ValueError(mensaje) from e
        except self.FoundExistingInstance:
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()


class ImportarInventoryTipoDocumentoConsecutivo(ImportModelInterface):
    tipo_documento_codigo = models.CharField(max_length=20, unique=True)
    bodega_descripcion = models.CharField(max_length=250, unique=True)
    consecutivo = models.IntegerField(default=0, validators=[MinValueValidator(0)])

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarInventoryTipoDocumentoConsecutivo({self.tipo_documento_codigo} - {self.bodega_descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return TipoDocumentoConsecutivo

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "tipo_documento": load_foreign_key(
                ForeignKeyTables.CoreTipoDocumento,
                self.tipo_documento_codigo,
                required=True,
            ),
            "bodega": load_foreign_key(
                ForeignKeyTables.CoreBodega,
                self.bodega_descripcion,
                required=True,
            ),
            "consecutivo": self.consecutivo,
        }

    def load_instance(self) -> models.Model:
        tipo_documento = load_foreign_key(
            ForeignKeyTables.CoreTipoDocumento,
            self.tipo_documento_codigo,
            required=True,
        )
        bodega = load_foreign_key(
            ForeignKeyTables.CoreBodega,
            self.bodega_descripcion,
            required=True,
        )
        return self.destination_model().objects.get(
            tipo_documento=tipo_documento,
            bodega=bodega,
        )


class ImportarInventoryResoluciones(ImportModelInterface):
    tipo_documento_codigo = models.CharField(max_length=250, unique=True)
    bodega_descripcion = models.CharField(max_length=250, unique=True)
    numero_resolucion = models.CharField(max_length=20, unique=True)
    fecha_expedicion = models.DateField(null=False)
    vigencia = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    factura_inicial = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    factura_final = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    prefijo_facturacion = models.CharField(max_length=5)
    clave_tecnica = models.CharField(max_length=250)
    fecha_hasta = models.DateField(null=True, blank=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarInventoryResoluciones({self.tipo_documento_codigo} - {self.bodega_descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Resolucion

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "tipo_documento": load_foreign_key(
                ForeignKeyTables.CoreTipoDocumento,
                self.tipo_documento_codigo,
                required=True,
            ),
            "bodega": load_foreign_key(
                ForeignKeyTables.CoreBodega,
                self.bodega_descripcion,
                required=True,
            ),
            "numero_resolucion": self.numero_resolucion,
            "fecha_expedicion": self.fecha_expedicion,
            "vigencia": self.vigencia,
            "factura_inicial": self.factura_inicial,
            "factura_final": self.factura_final,
            "prefijo_facturacion": self.prefijo_facturacion,
            "clave_tecnica": self.clave_tecnica,
            "fecha_hasta": self.fecha_hasta,
        }

    def load_instance(self) -> models.Model:
        tipo_documento = load_foreign_key(
            ForeignKeyTables.CoreTipoDocumento,
            self.tipo_documento_codigo,
            required=True,
        )
        bodega = load_foreign_key(
            ForeignKeyTables.CoreBodega,
            self.bodega_descripcion,
            required=True,
        )
        return self.destination_model().objects.get(
            tipo_documento=tipo_documento,
            bodega=bodega,
            numero_resolucion=self.numero_resolucion,
        )


class ImportarInventoryProducto(ImportModelInterface):
    codigo = models.CharField(max_length=100, blank=True, null=True)
    descripcion = models.CharField(max_length=250)
    precio = models.DecimalField(
        max_digits=12,
        decimal_places=4,
        blank=True,
        null=True,
        default=None,
    )
    unidad_medida_descripcion = models.CharField(max_length=250, blank=True, null=True)
    grupo_descripcion = models.CharField(max_length=250, blank=True, null=True)
    sub_grupo_descripcion = models.CharField(max_length=250, blank=True, null=True)
    tipo_inventario_descripcion = models.CharField(
        max_length=250, blank=True, null=True
    )
    tarifa_iva_descripcion = models.CharField(max_length=250, blank=True, null=True)
    tarifa_inc_descripcion = models.CharField(max_length=250, blank=True, null=True)
    tarifa_ibua_descripcion = models.CharField(max_length=250, blank=True, null=True)
    referencia = models.CharField(max_length=250, blank=True, null=True)
    detalles = models.CharField(max_length=500, blank=True, null=True)
    maneja_existencias = models.BooleanField(default=True)
    usar_en_facturacion = models.BooleanField(default=True)
    fecha_creacion = models.DateField(blank=True, null=True)
    costo_ultimo = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    contenido_mililitros = models.DecimalField(
        max_digits=6, decimal_places=2, default=0
    )
    icui_aplica = models.BooleanField(default=False)
    aiu_componente = models.CharField(max_length=100, blank=True, null=True)
    aiu_suma = models.BooleanField(default=False)
    es_kit = models.BooleanField(default=False)
    con_impuesto_licor = models.BooleanField(default=False)
    tipo_impuesto_licor_descripcion = models.CharField(
        max_length=250, blank=True, null=True
    )
    grado_alcohol = models.DecimalField(
        max_digits=6, decimal_places=2, default=0, blank=True, null=True
    )
    con_impuesto_cigarrillo = models.BooleanField(default=False)
    cantidad_de_unidades = models.DecimalField(
        max_digits=6, decimal_places=2, default=0, blank=True, null=True
    )

    class Meta:
        app_label = "importer"

    def __str__(self):
        codigo = (self.codigo or "").strip() if self.codigo else "(auto)"
        return f"ImportarInventoryProducto({codigo} - {self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Producto

    @staticmethod
    def _texto_celda(value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    def _codigo_enviado(self) -> str:
        from ewoa.importer.codigo_auto import codigo_efectivo_desde_staging

        return codigo_efectivo_desde_staging(self.codigo)

    def _precio_lista_1(self) -> Decimal | None:
        """
        Valor de precio de venta (lista 1) si la celda trae número.
        """
        if self.precio is None:
            return None
        try:
            valor = Decimal(str(self.precio))
        except Exception:
            return None
        if valor < 0:
            return None
        return valor

    def load_instance(self) -> Producto:
        codigo = self._codigo_enviado()
        if codigo:
            return Producto.objects.get(codigo=codigo)
        return Producto.objects.get(descripcion=self.descripcion.strip())

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        import uuid

        from ewoa.inventory.services.producto_precio_helpers import (
            ProductoPrecioHelpers,
        )
        from ewoa.inventory.services.producto_services import ProductoService

        try:
            destination_instance = self.load_instance()
            raise self.FoundExistingInstance(f"Ya existe: {destination_instance}")
        except ObjectDoesNotExist:
            destination_model = self.destination_model()
            campos = normalizar_campos_para_create(
                destination_model, self.obtener_campos_con_valor()
            )
            descripcion = (campos.get("descripcion") or "").strip()
            if not descripcion:
                raise ValueError(
                    "El campo 'descripcion' es requerido y no puede estar vacío."
                )

            codigo_autogenerado = not self._codigo_enviado()
            if codigo_autogenerado:
                campos["codigo"] = f"tmp{uuid.uuid4().hex}"[:100]

            precio_lista = self._precio_lista_1()

            ProductoService._validar_tarifa_iva_regimen_producto(campos)

            with transaction.atomic():
                destination_instance = destination_model.objects.create(**campos)
                if codigo_autogenerado:
                    ProductoService._aplicar_codigo_autogenerado_por_id(
                        destination_instance
                    )
                if precio_lista is not None:
                    ProductoPrecioHelpers.create_precios(
                        destination_instance,
                        [{"numero_precio": 1, "precio": precio_lista}],
                    )
        except self.FoundExistingInstance:
            raise
        finally:
            if save_import_instance:
                self.imported = True
                self.save()

    @classmethod
    def map_excel_field_names(cls) -> Dict[str, str]:
        """Mapea nombres de campos del Excel a nombres de campos del modelo.

        El Excel puede tener nombres ligeramente diferentes a los campos del modelo.
        """
        return {
            "subgrupo_descripcion": "sub_grupo_descripcion",
        }

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        def _fk_requerido(valor: Any) -> bool:
            return bool(self._texto_celda(valor))

        campos: Dict[str, Any] = {
            "descripcion": self.descripcion,
            "unidad_medida": load_foreign_key(
                ForeignKeyTables.CoreMeasureUnit,
                self._texto_celda(self.unidad_medida_descripcion) or "Unidad",
                required=True,
            ),
            "grupo": load_foreign_key(
                ForeignKeyTables.CoreGroup,
                self.grupo_descripcion,
                required=_fk_requerido(self.grupo_descripcion),
            ),
            "subgrupo": load_foreign_key(
                ForeignKeyTables.CoreSubgroup,
                self.sub_grupo_descripcion,
                required=_fk_requerido(self.sub_grupo_descripcion),
            ),
            "tipo_inventario": load_foreign_key(
                ForeignKeyTables.CoreInventoryType,
                self.tipo_inventario_descripcion,
                required=_fk_requerido(self.tipo_inventario_descripcion),
            ),
            "tarifa_iva": load_foreign_key(
                ForeignKeyTables.CoreTarifaIva,
                self.tarifa_iva_descripcion,
                required=_fk_requerido(self.tarifa_iva_descripcion),
            ),
            "tarifa_inc": load_foreign_key(
                ForeignKeyTables.CoreTarifaInc,
                self._texto_celda(
                    normalizar_tarifa_inc_importacion(self.tarifa_inc_descripcion)
                ),
                required=_fk_requerido(
                    normalizar_tarifa_inc_importacion(self.tarifa_inc_descripcion)
                ),
            ),
            "referencia": self.referencia,
            "detalles": (self.detalles or "")[:500] or None,
            "maneja_existencias": self.maneja_existencias,
            "usar_en_facturacion": True,
            "costo_ultimo": self.costo_ultimo,
            "contenido_mililitros": self.contenido_mililitros,
            "con_impuesto_cigarrillo": self.con_impuesto_cigarrillo,
            "cantidad_de_unidades": self.cantidad_de_unidades,
        }
        codigo_txt = self._codigo_enviado()
        if codigo_txt:
            campos["codigo"] = codigo_txt
        return campos


class ImportarInventoryKitComponente(ImportModelInterface):
    producto_kit_codigo = models.CharField(max_length=100, unique=True)
    producto_componente_codigo = models.CharField(max_length=100, unique=True)
    cantidad = models.DecimalField(max_digits=12, decimal_places=5, default=0)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarInventoryKitComponente({self.producto_kit_codigo} - {self.producto_componente_codigo})"

    @property
    def display_name(self) -> str:
        return str(self)

    def save(self, *args, **kwargs):
        """
        Override save para validar y convertir cantidad a Decimal antes de guardar.
        """
        from decimal import ConversionSyntax, Decimal

        # Validar y convertir cantidad si existe
        if hasattr(self, "cantidad") and self.cantidad is not None:
            try:
                # Si ya es Decimal, no hacer nada
                if isinstance(self.cantidad, Decimal):
                    pass
                # Si es string, intentar convertir
                elif isinstance(self.cantidad, str):
                    if not self.cantidad.strip():
                        self.cantidad = Decimal("0")
                    else:
                        self.cantidad = Decimal(self.cantidad.strip())
                # Si es número, convertir a Decimal
                elif isinstance(self.cantidad, (int, float)):
                    self.cantidad = Decimal(str(self.cantidad))
                else:
                    # Intentar convertir cualquier otro tipo
                    self.cantidad = Decimal(str(self.cantidad))
            except (ConversionSyntax, ValueError, TypeError) as e:
                # Si falla la conversión, lanzar ValueError con mensaje claro
                raise ValueError(
                    f"El valor '{self.cantidad}' no es un número decimal válido para el campo 'cantidad'. "
                    f"Debe ser un número (ejemplo: 10.5, 100, 0.25)."
                ) from e

        super().save(*args, **kwargs)

    def destination_model(self) -> Type[models.Model]:
        return KitComponente

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "producto_kit": load_foreign_key(
                ForeignKeyTables.CoreProduct,
                self.producto_kit_codigo,
                required=True,
            ),
            "producto_componente": load_foreign_key(
                ForeignKeyTables.CoreProduct,
                self.producto_componente_codigo,
                required=True,
            ),
            "cantidad": self.cantidad,
        }

    def load_instance(self) -> ModeloImportableExportable:
        producto_kit = load_foreign_key(
            ForeignKeyTables.CoreProduct,
            self.producto_kit_codigo,
            required=True,
        )
        producto_componente = load_foreign_key(
            ForeignKeyTables.CoreProduct,
            self.producto_componente_codigo,
            required=True,
        )
        return self.destination_model().objects.get(
            producto_kit=producto_kit,
            producto_componente=producto_componente,
        )


class ImportarInventoryDocumento(ImportModelInterface):
    tipo_documento_codigo = models.CharField(max_length=250, unique=True)
    prefijo = models.CharField(max_length=5, null=False, blank=False)
    numero_documento = models.IntegerField(
        default=0, validators=[MinValueValidator(0)], null=False, blank=False
    )
    fecha = models.DateField(null=False, blank=False)
    documento_externo = models.CharField(max_length=50, blank=True, null=True)
    tercero_identificacion = models.CharField(max_length=250, blank=True, null=True)
    direccion_despacho_direccion = models.CharField(
        max_length=250, blank=True, null=True
    )
    despacho_direccion = models.CharField(max_length=150, blank=True, null=True)
    despacho_ciudad_descripcion = models.CharField(
        max_length=250, blank=True, null=True
    )
    forma_de_pago_codigo = models.CharField(max_length=250, blank=True, null=True)
    vendedor_nombre = models.CharField(max_length=250, blank=True, null=True)
    estado_edicion = models.IntegerField(
        default=0,
        choices=EstadoEdicionChoices.choices,
    )
    anulado = models.BooleanField(default=False)
    origen = models.IntegerField(
        default=0,
        choices=OrigenChoices.choices,
    )
    orden_de_compra = models.CharField(max_length=50, blank=True, null=True)
    observaciones = models.TextField(blank=True, null=True)
    usuario_username = models.CharField(max_length=100, blank=True, null=True)
    estado_interfaz_cxc = models.SmallIntegerField(default=0)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return (
            f"ImportarInventoryDocumento({self.tipo_documento_codigo} - {self.prefijo})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Documento

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "tipo_documento": load_foreign_key(
                ForeignKeyTables.CoreTipoDocumento,
                self.tipo_documento_codigo,
                required=True,
            ),
            "despacho_ciudad": load_foreign_key(
                ForeignKeyTables.CoreCiudad,
                self.despacho_ciudad_descripcion,
                required=False,
            ),
            "direccion_despacho": load_foreign_key(
                ForeignKeyTables.CoreDireccionDespacho,
                self.direccion_despacho_direccion,
                required=False,
            ),
            "forma_de_pago": load_foreign_key(
                ForeignKeyTables.CoreFormaDePago,
                self.forma_de_pago_codigo,
                required=False,
            ),
            "vendedor": load_foreign_key(
                ForeignKeyTables.CoreVendedor,
                self.vendedor_nombre,
                required=False,
            ),
            "estado_edicion": self.estado_edicion,
            "anulado": self.anulado,
            "origen": self.origen,
            "prefijo": self.prefijo,
            "numero_documento": self.numero_documento,
            "fecha": self.fecha,
            "documento_externo": self.documento_externo,
            "tercero": load_foreign_key(
                ForeignKeyTables.CoreClientProvider,
                self.tercero_identificacion,
                required=False,
            ),
            "orden_de_compra": self.orden_de_compra,
            "observaciones": self.observaciones,
            "usuario": load_foreign_key(
                ForeignKeyTables.CoreUsuario,
                self.usuario_username,
                required=False,
            ),
            "estado_interfaz_cxc": getattr(self, "estado_interfaz_cxc", 0),
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(
            tipo_documento=self.tipo_documento_codigo,
            prefijo=self.prefijo,
            numero_documento=self.numero_documento,
        )


class ImportarInventoryDocumentoItem(ImportModelInterface):
    numero_item = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    bodega_descripcion = models.CharField(max_length=250, unique=True)
    producto_descripcion = models.CharField(max_length=250, unique=True)
    centro_costo_descripcion = models.CharField(max_length=250, unique=True)
    tercero_nombre = models.CharField(max_length=250, blank=True, null=True)
    cantidad = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    costo_unitario = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    costo_total = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    precio_unitario = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    precio_total = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    impuesto_iva_descripcion = models.CharField(max_length=250, unique=True)
    impuesto_inc_descripcion = models.CharField(max_length=250, unique=True)
    ibua_contenido = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    ibua_tarifa = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    icui_tarifa = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    icui_valor = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    impuesto_icl_valor = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    impuesto_icl_total = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    descuento_porcentaje = models.DecimalField(
        max_digits=3, decimal_places=2, default=0
    )
    descuento_valor = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    bodega_destino_descripcion = models.CharField(max_length=250, unique=True)
    traslado_costo_unitario = models.DecimalField(
        max_digits=15, decimal_places=8, default=0
    )
    traslado_costo_total = models.DecimalField(
        max_digits=15, decimal_places=8, default=0
    )
    tot_valor_total = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    tot_base = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    tot_valor_iva = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    tot_base_inc = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    tot_valor_inc = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    tot_descuento = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    tot_gran_total = models.DecimalField(max_digits=15, decimal_places=8, default=0)
    observaciones = models.TextField(blank=True, null=True)

    class Meta:
        app_label = "importer"

    def __str__(self):
        return f"ImportarInventoryDocumentoItem({self.numero_item} - {self.bodega_descripcion} - {self.producto_descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return Documento

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        return {
            "bodega": load_foreign_key(
                ForeignKeyTables.CoreBodega,
                self.bodega_descripcion,
                required=True,
            ),
            "producto": load_foreign_key(
                ForeignKeyTables.CoreProduct,
                self.producto_descripcion,
                required=True,
            ),
            "centro_costo": load_foreign_key(
                ForeignKeyTables.CoreCostCenter,
                self.centro_costo_descripcion,
                required=True,
            ),
            "tercero": load_foreign_key(
                ForeignKeyTables.CoreClientProvider,
                self.tercero_nombre,
                required=False,
            ),
            "cantidad": self.cantidad,
            "costo_unitario": self.costo_unitario,
            "costo_total": self.costo_total,
            "precio_unitario": self.precio_unitario,
            "precio_total": self.precio_total,
            "impuesto_iva": load_foreign_key(
                ForeignKeyTables.CoreTarifaIva,
                self.impuesto_iva_descripcion,
                required=True,
            ),
            "impuesto_inc": load_foreign_key(
                ForeignKeyTables.CoreTarifaInc,
                self.impuesto_inc_descripcion,
                required=True,
            ),
            "ibua_contenido": self.ibua_contenido,
            "ibua_tarifa": self.ibua_tarifa,
            "icui_tarifa": self.icui_tarifa,
            "icui_valor": self.icui_valor,
            "impuesto_icl_valor": self.impuesto_icl_valor,
            "impuesto_icl_total": self.impuesto_icl_total,
            "descuento_porcentaje": self.descuento_porcentaje,
            "descuento_valor": self.descuento_valor,
            "bodega_destino": load_foreign_key(
                ForeignKeyTables.CoreBodega,
                self.bodega_destino_descripcion,
                required=True,
            ),
            "traslado_costo_unitario": self.traslado_costo_unitario,
            "traslado_costo_total": self.traslado_costo_total,
            "tot_valor_total": self.tot_valor_total,
            "tot_base": self.tot_base,
            "tot_valor_iva": self.tot_valor_iva,
            "tot_base_inc": self.tot_base_inc,
            "tot_valor_inc": self.tot_valor_inc,
            "tot_descuento": self.tot_descuento,
            "tot_gran_total": self.tot_gran_total,
            "observaciones": self.observaciones,
        }

    def load_instance(self) -> ModeloImportableExportable:
        return self.destination_model().objects.get(
            documento=self.documento_codigo,
            numero_item=self.numero_item,
        )
