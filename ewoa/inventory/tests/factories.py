"""
Factories para tests del módulo inventory.
"""

import random
import time
import uuid
from decimal import Decimal

import factory
from django.contrib.auth import get_user_model
from factory.django import DjangoModelFactory
from faker import Faker

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Ciudad
from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.common.tests.factories import (
    CentroDeCostoFactory,
    CiudadFactory,
    TerceroFactory,
    VendedoresFactory,
)
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.tests.factories import TipoDeInventarioFactory, UnidadDeMedidaFactory
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoAcuseChoices,
    EstadoEnvioChoices,
    EstadoPagoChoices,
    EstadoRespuestaAcuseChoices,
    SaldoProducto,
)
from ewoa.inventory.models.forma_pago import (
    FormaDePago,
    FormaDePagoPlazo,
    MedioPagoDian,
)
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.productos import PapProducto, Producto
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaImpuesto,
    DianIbuaTarifa,
    DianIcuiTarifa,
    DianImpuestoCigarrilloTarifa,
    DianImpuestoLicorTarifa,
    DianMotivosNotasDC,
    DianTarifaInc,
    DianTarifaIva,
    DianTiposImpuestoLicorTipo,
    DianTiposOperaciones,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqOperadorCrediticioChoices,
    CabReqTipoDocumentoChoices,
    NaturalezaChoices,
    TipoDocumento,
    TipoDocumentoConsecutivo,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.users.tests.factories import UserFactory

fake = Faker(["es_ES"])


class GrupoFactory(DjangoModelFactory):
    """
    Factory para Grupo.
    """

    class Meta:
        model = Grupo

    descripcion = factory.LazyFunction(lambda: f"Grupo {uuid.uuid4().hex[:8]}")


class GastoFactory(DjangoModelFactory):
    """
    Factory para gasto del catálogo (código/nombre únicos).
    """

    class Meta:
        model = Gasto

    codigo = factory.LazyFunction(lambda: f"G{uuid.uuid4().hex[:8]}")
    nombre = factory.LazyFunction(lambda: f"Gasto {uuid.uuid4().hex[:8]}")
    activo = True


class SubgrupoFactory(DjangoModelFactory):
    """
    Factory para Subgrupo.
    """

    class Meta:
        model = Subgrupo

    descripcion = factory.LazyFunction(lambda: f"Subgrupo {uuid.uuid4().hex[:8]}")
    grupo = factory.SubFactory(GrupoFactory)


class MedioPagoDianFactory(DjangoModelFactory):
    """
    Factory para MedioPagoDian.
    """

    class Meta:
        model = MedioPagoDian

    codigo = factory.LazyFunction(lambda: f"MP{uuid.uuid4().hex[:16]}"[:20])
    descripcion = factory.LazyFunction(
        lambda: f"Medio de Pago DIAN {uuid.uuid4().hex[:8]}"
    )
    faclatam_id = factory.Sequence(lambda n: 9_000_000 + n)


class FormaDePagoFactory(DjangoModelFactory):
    """
    Factory para FormaDePago.
    """

    class Meta:
        model = FormaDePago

    descripcion = factory.Sequence(lambda n: f"Forma de Pago {n}")
    solicitar_numero_autorizacion = False
    medio_pago_dian = factory.SubFactory(MedioPagoDianFactory)
    metodo_pago_dian = 0  # SIN_DEFINIR
    codigo_externo = factory.Sequence(lambda n: f"FP{n:03d}")


class FormaDePagoPlazoFactory(DjangoModelFactory):
    """
    Factory para FormaDePagoPlazo.
    """

    class Meta:
        model = FormaDePagoPlazo

    forma_de_pago = factory.SubFactory(FormaDePagoFactory)
    plazo = factory.Sequence(lambda n: n + 1)
    porcentaje_valor = factory.Sequence(lambda n: (n % 100) + 1)
    porcentaje_iva = factory.Sequence(lambda n: (n % 20) + 1)


class DianTarifaIvaFactory(DjangoModelFactory):
    """
    Factory para DianTarifaIva.
    """

    class Meta:
        model = DianTarifaIva

    descripcion = factory.LazyFunction(
        lambda: f"Tasa IVA {hash(str(time.time())) % 10000:04d}%"
    )
    porcentaje = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=2, right_digits=2, positive=True))
        )
    )
    exento = False
    excluido = False


class DianTarifaIncFactory(DjangoModelFactory):
    """
    Factory para DianTarifaInc.
    """

    class Meta:
        model = DianTarifaInc

    descripcion = factory.Sequence(lambda n: f"Tarifa INC {n + 1}%")
    porcentaje = factory.Sequence(
        lambda n: Decimal(f"{n % 50 + 1}.{(n * 13) % 100:02d}")
    )


class DianIbuaImpuestoFactory(DjangoModelFactory):
    """
    Factory para DianIbuaImpuesto.
    """

    class Meta:
        model = DianIbuaImpuesto

    descripcion = factory.Sequence(lambda n: f"Rango {n} gramos")
    orden = factory.Sequence(lambda n: n + 1)


class DianIbuaTarifaFactory(DjangoModelFactory):
    """
    Factory para DianIbuaTarifa.
    """

    class Meta:
        model = DianIbuaTarifa

    anio = factory.LazyFunction(lambda: fake.year())
    ibua_rango_gramo = factory.SubFactory(DianIbuaImpuestoFactory)
    tarifa = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=3, right_digits=2, positive=True))
        )
    )


class DianIcuiTarifaFactory(DjangoModelFactory):
    """
    Factory para DianIcuiTarifa.
    """

    class Meta:
        model = DianIcuiTarifa

    anio = factory.LazyFunction(lambda: fake.year())
    tarifa = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=3, right_digits=2, positive=True))
        )
    )


class DianTiposImpuestoLicorTipoFactory(DjangoModelFactory):
    """
    Factory para DianTiposImpuestoLicorTipo.
    """

    class Meta:
        model = DianTiposImpuestoLicorTipo

    descripcion = factory.LazyFunction(
        lambda: f"Tipo Impuesto Licor {uuid.uuid4().hex[:8]}"
    )


class DianImpuestoLicorTarifaFactory(DjangoModelFactory):
    """
    Factory para DianImpuestoLicorTarifa.
    """

    class Meta:
        model = DianImpuestoLicorTarifa

    anio = factory.LazyFunction(lambda: random.randint(2025, 3000))
    impuesto_licor_tipo = factory.LazyFunction(
        lambda: DianTiposImpuestoLicorTipo.objects.order_by("?").first()
        or DianTiposImpuestoLicorTipoFactory()
    )
    tarifa = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=3, right_digits=2, positive=True))
        )
    )


class DianImpuestoCigarrilloTarifaFactory(DjangoModelFactory):
    """
    Factory para DianImpuestoCigarrilloTarifa.
    """

    class Meta:
        model = DianImpuestoCigarrilloTarifa

    anio = factory.LazyFunction(lambda: random.randint(2025, 3000))
    tarifa = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=3, right_digits=2, positive=True))
        )
    )


class BodegaFactory(DjangoModelFactory):
    """
    Factory para Bodega.
    """

    class Meta:
        model = Bodega

    descripcion = factory.Sequence(lambda n: f"Bodega {n}")
    prefijo = factory.LazyFunction(lambda: uuid.uuid4().hex[:5].upper())
    centro_costo = factory.SubFactory(CentroDeCostoFactory)
    ciudad = factory.SubFactory(CiudadFactory)
    maneja_existencias = True
    activo = True
    direccion = factory.Faker("address", locale="es_ES")
    telefono = factory.Faker("phone_number", locale="es_ES")


class TipoDocumentoFactory(DjangoModelFactory):
    """
    Factory para TipoDocumento.
    """

    class Meta:
        model = TipoDocumento

    codigo = factory.LazyFunction(lambda: f"TD{uuid.uuid4().hex[:18].upper()}")
    descripcion = factory.LazyFunction(lambda: f"Tipo Documento {uuid.uuid4()}")
    naturaleza = factory.Iterator([choice.value for choice in NaturalezaChoices])
    clase_documento = 10
    es_documento_electronico = factory.Faker("boolean")
    afecta_inventario = True
    requiere_cantidad = True
    toma_costo_promedio = True
    control_precio_venta = False
    cab_req_forma_pago = factory.Iterator(
        [choice.value for choice in CabReqFormaPagoChoices]
    )
    cab_req_tercero = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_dir_despacho = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_patron_contable = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_documento_externo = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_vendedor = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_inc_bolsa = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_propina = CabReqTipoDocumentoChoices.NO
    cab_req_domicilio = CabReqTipoDocumentoChoices.NO
    cab_req_flete = CabReqTipoDocumentoChoices.NO
    cab_req_orden_de_compra = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_contrato = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_observacion = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    cab_req_operador_crediticio = factory.Iterator(
        [choice.value for choice in CabReqOperadorCrediticioChoices]
    )
    det_req_tarifa_iva = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    det_req_tarifa_impoconsumo = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    det_req_descuento_porcentaje = CabReqTipoDocumentoChoices.SI_OPCIONAL
    det_req_descuento_dinero = CabReqTipoDocumentoChoices.SI_OPCIONAL
    det_req_vendedor = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    det_req_centro_de_costo = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    det_req_tercero01 = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )
    det_req_observacion = factory.Iterator(
        [choice.value for choice in CabReqTipoDocumentoChoices]
    )


class TipoDocumentoConsecutivoFactory(DjangoModelFactory):
    """
    Factory para TipoDocumentoConsecutivo.
    """

    class Meta:
        model = TipoDocumentoConsecutivo

    tipo_documento = factory.LazyFunction(
        lambda: TipoDocumento.objects.order_by("?").first() or TipoDocumentoFactory()
    )
    bodega = factory.LazyFunction(
        lambda: Bodega.objects.order_by("?").first() or BodegaFactory()
    )
    consecutivo = factory.LazyFunction(lambda: fake.random_int(min=0, max=9999))


class ProductoFactory(factory.django.DjangoModelFactory):
    """
    Factory para el modelo Producto.
    """

    class Meta:
        model = "inventory.Producto"

    codigo = factory.Sequence(lambda n: f"PROD{n:03d}")
    descripcion = factory.Faker("sentence", nb_words=3)
    unidad_medida = factory.LazyFunction(
        lambda: UnidadDeMedida.objects.order_by("?").first() or UnidadDeMedidaFactory()
    )
    grupo = factory.LazyFunction(
        lambda: Grupo.objects.order_by("?").first() or GrupoFactory()
    )
    subgrupo = factory.SubFactory(
        SubgrupoFactory,
        grupo=factory.SelfAttribute("..grupo"),
    )
    tipo_inventario = factory.LazyFunction(
        lambda: TipoDeInventario.objects.order_by("?").first()
        or TipoDeInventarioFactory()
    )
    tarifa_iva = factory.LazyFunction(
        lambda: DianTarifaIva.objects.order_by("?").first() or DianTarifaIvaFactory()
    )
    tarifa_inc = factory.LazyFunction(
        lambda: DianTarifaInc.objects.order_by("?").first() or DianTarifaIncFactory()
    )
    tarifa_ibua = factory.LazyFunction(
        lambda: DianIbuaTarifa.objects.order_by("?").first() or DianIbuaTarifaFactory()
    )
    referencia = factory.Faker("bothify", text="REF###")
    maneja_existencias = True
    usar_en_facturacion = True
    fecha_creacion = factory.Faker("date")
    costo_ultimo = 0
    contenido_mililitros = 0
    icui_aplica = False
    aiu_componente = factory.Iterator(["Ninguno", "A", "I", "U"])
    aiu_suma = False
    foto = None


# ===== FACTORIES PARA MODELOS DE PRODUCTOS =====


class ProductoCodigoBarraFactory(factory.django.DjangoModelFactory):
    """
    Factory para ProductoCodigoBarra.
    """

    class Meta:
        model = "inventory.ProductoCodigoBarra"

    producto = factory.LazyFunction(
        lambda: Producto.objects.order_by("?").first() or ProductoFactory()
    )
    codigo_barra = factory.Faker("ean13")


class ProductoPrecioFactory(factory.django.DjangoModelFactory):
    """
    Factory para ProductoPrecio.
    """

    class Meta:
        model = "inventory.ProductoPrecio"

    producto = factory.LazyFunction(
        lambda: Producto.objects.order_by("?").first() or ProductoFactory()
    )
    numero_precio = factory.Sequence(lambda n: n + 1)
    precio = factory.Faker("pydecimal", left_digits=6, right_digits=4, positive=True)
    activo = True


class PrecioEtiquetaFactory(factory.django.DjangoModelFactory):
    """
    Factory para PrecioEtiqueta.
    """

    class Meta:
        model = "inventory.PrecioEtiqueta"

    numero_precio = factory.Sequence(lambda n: n + 1)
    etiqueta = factory.Sequence(lambda n: f"Precio {n + 1}")
    activo = True


class ProductoEtiquetaFactory(factory.django.DjangoModelFactory):
    """
    Factory para ProductoEtiqueta.
    """

    class Meta:
        model = "inventory.ProductoEtiqueta"

    etiqueta = factory.Sequence(lambda n: f"Etiqueta {n + 1}")


class PapProductoFactory(factory.django.DjangoModelFactory):
    """
    Factory para PapProducto.
    """

    class Meta:
        model = "inventory.PapProducto"

    codigo = factory.Sequence(lambda n: f"PAP{n:03d}")
    descripcion = factory.Faker("sentence", nb_words=3)
    unidad_medida = factory.LazyFunction(
        lambda: UnidadDeMedida.objects.order_by("?").first() or UnidadDeMedidaFactory()
    )
    grupo = factory.LazyFunction(
        lambda: Grupo.objects.order_by("?").first() or GrupoFactory()
    )
    subgrupo = factory.LazyFunction(
        lambda: Subgrupo.objects.order_by("?").first() or SubgrupoFactory()
    )
    tipo_inventario = factory.LazyFunction(
        lambda: TipoDeInventario.objects.order_by("?").first()
        or TipoDeInventarioFactory()
    )
    tarifa_iva = factory.LazyFunction(
        lambda: DianTarifaIva.objects.order_by("?").first() or DianTarifaIvaFactory()
    )
    tarifa_inc = factory.LazyFunction(
        lambda: DianTarifaInc.objects.order_by("?").first() or DianTarifaIncFactory()
    )
    tarifa_ibua = factory.LazyFunction(
        lambda: DianIbuaTarifa.objects.order_by("?").first() or DianIbuaTarifaFactory()
    )
    producto = factory.Sequence(lambda n: n + 1)
    deleted_by = factory.Faker("name")
    activo = True


class PapProductoCodigoBarraFactory(factory.django.DjangoModelFactory):
    """
    Factory para PapProductoCodigoBarra.
    """

    class Meta:
        model = "inventory.PapProductoCodigoBarra"

    codigo_barra = factory.Sequence(lambda n: n + 1)
    producto = factory.LazyFunction(
        lambda: PapProducto.objects.order_by("?").first() or PapProductoFactory()
    )
    codigo_de_barra = factory.Faker("ean13")


class PapProductoPrecioFactory(factory.django.DjangoModelFactory):
    """
    Factory para PapProductoPrecio.
    """

    class Meta:
        model = "inventory.PapProductoPrecio"

    producto_precio = factory.Sequence(lambda n: n + 1)
    producto = factory.Sequence(lambda n: n + 1)
    numero_precio = factory.Sequence(lambda n: n + 1)
    precio = factory.Faker("pydecimal", left_digits=6, right_digits=4, positive=True)
    activo = True


class PapPrecioEtiquetaFactory(factory.django.DjangoModelFactory):
    """
    Factory para PapPrecioEtiqueta.
    """

    class Meta:
        model = "inventory.PapPrecioEtiqueta"

    precio_etiqueta = factory.Sequence(lambda n: n + 1)
    numero_precio = factory.Sequence(lambda n: n + 1)
    etiqueta = factory.Sequence(lambda n: f"Precio Papelera {n + 1}")
    activo = True


class PapProductoEtiquetaFactory(factory.django.DjangoModelFactory):
    """
    Factory para PapProductoEtiqueta.
    """

    class Meta:
        model = "inventory.PapProductoEtiqueta"

    producto_etiqueta = factory.Sequence(lambda n: n + 1)
    producto = factory.Sequence(lambda n: n + 1)
    etiqueta = factory.Sequence(lambda n: f"Etiqueta Papelera {n + 1}")
    activo = True


class KitComponenteFactory(factory.django.DjangoModelFactory):
    """
    Factory para KitComponente.
    """

    class Meta:
        model = "inventory.KitComponente"

    producto_kit = factory.LazyFunction(
        lambda: Producto.objects.order_by("?").first() or ProductoFactory()
    )
    producto_componente = factory.LazyFunction(
        lambda: Producto.objects.order_by("?").first() or ProductoFactory()
    )
    cantidad = factory.Faker("pydecimal", left_digits=3, right_digits=4, positive=True)


class ResolucionesFactory(DjangoModelFactory):
    """
    Factory para Resolucion.
    """

    class Meta:
        model = Resolucion

    tipo_documento = factory.LazyFunction(
        lambda: TipoDocumento.objects.order_by("?").first() or TipoDocumentoFactory()
    )
    bodega = factory.LazyFunction(
        lambda: Bodega.objects.order_by("?").first() or BodegaFactory()
    )
    numero_resolucion = factory.Sequence(lambda n: f"RES-{n:04d}")
    # tipo, vigencia, factura_inicial/final: valores por defecto del factory
    fecha_expedicion = factory.LazyFunction(
        lambda: fake.date_between(start_date="-1y", end_date="today")
    )
    prefijo_facturacion = factory.LazyFunction(
        lambda: fake.lexify(text="??", letters="ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    )
    clave_tecnica = factory.LazyFunction(
        lambda: fake.hexify(text="^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^")
    )
    fecha_hasta = factory.LazyFunction(
        lambda: fake.date_between(start_date="today", end_date="+2y")
    )


class DocumentoFactory(DjangoModelFactory):
    """
    Factory para Documento.
    """

    class Meta:
        model = "inventory.Documento"

    tipo_de_documento = factory.LazyFunction(
        lambda: TipoDocumento.objects.order_by("?").first() or TipoDocumentoFactory()
    )
    prefijo = factory.LazyFunction(
        lambda: fake.lexify(text="??", letters="ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    )
    numero_documento = factory.Sequence(lambda n: n + 1)
    fecha = factory.LazyFunction(lambda: fake.date_this_year())
    documento_externo = factory.Sequence(lambda n: f"EXT-{n:04d}")
    estado_edicion = 0  # EstadoEdicionChoices.EN_EDICION
    anulado = False
    origen = 1  # OrigenChoices.DIGITADO
    estado_pago = EstadoPagoChoices.SIN_PAGAR
    tercero = factory.LazyFunction(
        lambda: Tercero.objects.order_by("?").first() or TerceroFactory()
    )
    despacho_direccion = factory.Faker("address", locale="es_ES")
    despacho_ciudad = factory.LazyFunction(
        lambda: Ciudad.objects.order_by("?").first() or CiudadFactory()
    )
    forma_de_pago = factory.LazyFunction(
        lambda: FormaDePago.objects.order_by("?").first() or FormaDePagoFactory()
    )
    vendedor = factory.LazyFunction(
        lambda: Vendedores.objects.order_by("?").first() or VendedoresFactory()
    )
    orden_de_compra = factory.Sequence(lambda n: f"OC-{n:04d}")
    observaciones = factory.Faker("sentence", nb_words=10)
    tot_descuento = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_valor_iva = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_valor_inc = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_valor_ibua = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_valor_icui = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_gran_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )


class DocumentoImpresionFactory(DjangoModelFactory):
    """
    Factory para DocumentoImpresion.
    """

    class Meta:
        model = "inventory.DocumentoImpresion"

    documento = factory.LazyFunction(
        lambda: Documento.objects.order_by("?").first() or DocumentoFactory()
    )
    usuario = factory.Faker("user_name")


class DocumentoItemFactory(DjangoModelFactory):
    """
    Factory para DocumentoItem.
    """

    class Meta:
        model = "inventory.DocumentoItem"

    documento = factory.LazyFunction(
        lambda: Documento.objects.order_by("?").first() or DocumentoFactory()
    )
    numero_item = factory.Sequence(lambda n: n + 1)
    bodega = factory.LazyFunction(
        lambda: Bodega.objects.order_by("?").first() or BodegaFactory()
    )
    producto = factory.LazyFunction(
        lambda: Producto.objects.order_by("?").first() or ProductoFactory()
    )
    centro_costo = factory.LazyFunction(
        lambda: CentroDeCosto.objects.order_by("?").first() or CentroDeCostoFactory()
    )
    tercero = factory.LazyFunction(
        lambda: Tercero.objects.order_by("?").first() or TerceroFactory()
    )
    cantidad = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    costo_unitario = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    costo_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    precio_unitario = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    precio_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    impuesto_iva = factory.LazyFunction(
        lambda: DianTarifaIva.objects.order_by("?").first() or DianTarifaIvaFactory()
    )
    impuesto_iva_porcentaje = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    impuesto_inc = factory.LazyFunction(
        lambda: DianTarifaInc.objects.order_by("?").first() or DianTarifaIncFactory()
    )
    impuesto_inc_porcentaje = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    ibua_contenido = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    ibua_tarifa = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    icui_tarifa = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    icui_valor = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    impuesto_icl_valor = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    impuesto_icl_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    descuento_porcentaje = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    descuento_valor = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=1, right_digits=2, positive=True))
        )
    )
    bodega_destino = factory.LazyFunction(
        lambda: Bodega.objects.order_by("?").first() or BodegaFactory()
    )
    traslado_costo_unitario = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    traslado_costo_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_valor_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_base = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_valor_iva = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_base_inc = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_valor_inc = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_descuento = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    tot_gran_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    observaciones = factory.LazyFunction(lambda: fake.text(max_nb_chars=200))


class DocumentoElectronicoFactory(DjangoModelFactory):
    """
    Factory para DocumentoElectronico.
    """

    class Meta:
        model = "inventory.DocumentoElectronico"

    documento = factory.LazyFunction(
        lambda: Documento.objects.order_by("?").first() or DocumentoFactory()
    )
    estado_envio = EstadoEnvioChoices.ENVIANDO
    fecha_hora_envio = factory.LazyFunction(lambda: fake.date_time_this_year())
    cufe = factory.LazyFunction(lambda: fake.bothify(text="CUFE-####-?????"))
    consecutivo_documento = factory.LazyFunction(
        lambda: fake.bothify(text="CON-####-?????")
    )
    response_respuesta = factory.LazyFunction(
        lambda: fake.bothify(text="RESP-####-?????")
    )
    response_fecha_hora = factory.LazyFunction(lambda: fake.date_time_this_year())
    response_resultado = factory.LazyFunction(
        lambda: fake.bothify(text="RESULT-####-?????")
    )
    response_mensaje = factory.LazyFunction(lambda: fake.text(max_nb_chars=200))
    documento_xml = factory.LazyFunction(lambda: fake.text(max_nb_chars=200))
    request_object = factory.LazyFunction(lambda: fake.text(max_nb_chars=200))
    response_object = factory.LazyFunction(lambda: fake.text(max_nb_chars=200))
    acuse_estado = EstadoAcuseChoices.REALIZADO
    acuse_respuesta = EstadoRespuestaAcuseChoices.ESPERANDO
    acuse_comentario = factory.LazyFunction(lambda: fake.text(max_nb_chars=200))
    motivo_nota_dian = factory.LazyFunction(
        lambda: DianMotivosNotasDC.objects.order_by("?").first()
    )
    tipo_de_operacion_dian = factory.LazyFunction(
        lambda: DianTiposOperaciones.objects.order_by("?").first()
    )


class DocumentoPagoFactory(DjangoModelFactory):
    """
    Factory para DocumentoPago.
    """

    class Meta:
        model = "inventory.DocumentoPago"

    documento = factory.SubFactory(DocumentoFactory)
    # Siempre forma nueva: unique (documento, forma_pago, es_domicilio).
    # Reusar FormaDePago.objects.order_by("?") chocaba al crear 2+ pagos del mismo doc.
    forma_pago = factory.SubFactory(FormaDePagoFactory)
    valor_pago = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    valor_cambio = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    valor_propina = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    usuario = factory.LazyFunction(
        lambda: get_user_model().objects.order_by("?").first() or UserFactory()
    )
    es_domicilio = False


class SaldoProductoFactory(DjangoModelFactory):
    """
    Factory para SaldoProducto.
    """

    class Meta:
        model = SaldoProducto

    anio = factory.LazyFunction(lambda: random.randint(2025, 3000))
    mes = factory.LazyFunction(lambda: random.randint(1, 12))
    bodega = factory.LazyFunction(
        lambda: Bodega.objects.order_by("?").first() or BodegaFactory()
    )
    producto = factory.LazyFunction(
        lambda: Producto.objects.order_by("?").first() or ProductoFactory()
    )
    saldo_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    costo_total = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
    ultimo_costo = factory.LazyFunction(
        lambda: Decimal(
            str(fake.pydecimal(left_digits=6, right_digits=6, positive=True))
        )
    )
