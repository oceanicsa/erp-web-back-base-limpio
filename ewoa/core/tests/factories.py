import time
from decimal import Decimal
from typing import List, NamedTuple

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.common.models.regimen import Regimen
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.models.suscriptor import (
    EstadoSuscriptorChoices,
    Suscriptor,
    SuscriptorContacto,
    SuscriptorEmpresa,
    SuscriptorRestriccion,
)
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)
from ewoa.users.models import User

from ..models import (
    Concepto,
    CondicionPago,
    ConfiguracionGeneral,
    Disenio,
    UnidadDeMedida,
    UnidadDeMedidaDian,
    UnidadDeNegocio,
)


class ConceptoFactory(DjangoModelFactory):
    class Meta:
        model = Concepto
        django_get_or_create = (
            "codigo",
            "descripcion",
        )

    codigo = factory.Sequence(lambda n: "concept_%d" % n)
    descripcion = factory.Sequence(lambda n: "concepto description_%d" % n)


class CentroDeCostoFactory(DjangoModelFactory):
    class Meta:
        model = CentroDeCosto
        django_get_or_create = ("descripcion",)

    descripcion = factory.Sequence(lambda n: f"Centro de Costo {n}")


class PaisFactory(DjangoModelFactory):
    class Meta:
        model = Pais
        django_get_or_create = ("descripcion",)

    descripcion = factory.Sequence(lambda n: "pais description_%d" % n)
    codigo_iso = factory.Sequence(
        lambda n: f"{chr(65 + (n % 26))}{chr(65 + ((n // 26) % 26))}"
    )


class DisenioFactory(DjangoModelFactory):
    class Meta:
        model = Disenio
        django_get_or_create = (
            "codigo",
            "descripcion",
        )

    codigo = factory.Sequence(lambda n: "design_%d" % n)
    descripcion = factory.Sequence(lambda n: "disenio description_%d" % n)


class TipoDeInventarioFactory(DjangoModelFactory):
    class Meta:
        model = TipoDeInventario
        django_get_or_create = ("descripcion",)

    descripcion = factory.Sequence(lambda n: "inventorytype description_%d" % n)
    tipo_inventario = TipoInventarioClasificacionChoices.NO_DEFINIDO


class RegionFactory(DjangoModelFactory):
    class Meta:
        model = Region
        django_get_or_create = ("descripcion", "pais")

    descripcion = factory.Sequence(lambda n: "Region description_%d" % n)
    pais = factory.SubFactory(PaisFactory)


class CiudadFactory(DjangoModelFactory):
    class Meta:
        model = Ciudad

    descripcion = factory.LazyFunction(
        lambda: f"Ciudad description_{hash(str(time.time())) % 10000:04d}"
    )
    region = factory.SubFactory(RegionFactory)
    codigo_dane = factory.Sequence(lambda n: f"CIU{n:05d}")


class TipoDeIdentificacionFactory(DjangoModelFactory):
    class Meta:
        model = TipoDeIdentificacion
        django_get_or_create = (
            "codigo_dian",
            "descripcion",
        )

    codigo_dian = factory.Sequence(lambda n: f"{(n % 99) + 1:02d}")
    descripcion = factory.Sequence(lambda n: "id type description_%d" % n)
    requiere_nombre_completo = True
    reportar_direccion = True
    faclatam_id = factory.Sequence(lambda n: n + 1)


class TerceroFactory(DjangoModelFactory):
    class Meta:
        model = Tercero
        django_get_or_create = (
            "tipo_identificacion",
            "identificacion",
            "es_cliente",
            "es_proveedor",
        )

    tipo_identificacion = factory.LazyFunction(
        lambda: TipoDeIdentificacion.objects.order_by("?").first()
        or TipoDeIdentificacionFactory()
    )
    identificacion = factory.Sequence(lambda n: "tercero_%d" % n)
    es_cliente = True
    es_proveedor = True


class CondicionPagoFactory(DjangoModelFactory):
    class Meta:
        model = CondicionPago
        django_get_or_create = (
            "codigo",
            "descripcion",
        )

    codigo = factory.Sequence(lambda n: "condpago_%d" % n)
    descripcion = factory.Sequence(lambda n: "condicion de pago desc-%d" % n)
    dias = 30


class FormaPagoFactory(DjangoModelFactory):
    class Meta:
        model = FormaDePago
        django_get_or_create = (
            "codigo",
            "descripcion",
        )

    codigo = factory.Sequence(lambda n: "formapago_%d" % n)
    descripcion = factory.Sequence(lambda n: "forma de pago desc-%d" % n)
    efectivo = True
    termino_en_dias = 0


class UnidadDeNegocioFactory(DjangoModelFactory):
    class Meta:
        model = UnidadDeNegocio
        django_get_or_create = (
            "codigo",
            "descripcion",
        )

    codigo = factory.Sequence(lambda n: "BU_%d" % n)
    descripcion = factory.Sequence(lambda n: "business unit description_%d" % n)


class RegimenFactory(DjangoModelFactory):
    """Factory para el modelo Regimen."""

    class Meta:
        model = Regimen
        django_get_or_create = ("descripcion",)

    descripcion = factory.Sequence(lambda n: f"Régimen Test {n}")


class ActividadEconomicaFactory(DjangoModelFactory):
    """Factory para el modelo ActividadEconomica."""

    class Meta:
        model = ActividadEconomica
        django_get_or_create = (
            "codigo",
            "descripcion",
        )

    codigo = factory.LazyFunction(
        lambda: f"ACT{int(time.time() * 1000) % 10000:04d}"[:20]
    )  # Usar timestamp para códigos únicos y cortos
    descripcion = factory.LazyFunction(
        lambda: f"Actividad Económica Test {int(time.time() * 1000) % 10000:04d}"
    )


def _asegurar_config_bd_suscriptores():
    """Suscriptor.save exige host/puerto en ConfiguracionGeneral al crear."""
    from ewoa.core.models.configuracion_general import (
        ConfiguracionGeneral,
        ConfiguracionGeneralOpciones,
    )

    ConfiguracionGeneral.objects.get_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBHost.value,
        defaults={"valor_texto": "localhost"},
    )
    ConfiguracionGeneral.objects.get_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBPort.value,
        defaults={"valor_texto": "5432"},
    )


class SuscriptorFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Suscriptor

    identificacion = factory.Sequence(lambda n: f"SUB{n:06d}")
    nombre = factory.Sequence(lambda n: f"Suscriptor Test {n}")
    email = factory.Sequence(lambda n: f"suscriptor{n}@test.com")
    telefono = factory.Sequence(lambda n: f"300{n:06d}")
    direccion = factory.Sequence(lambda n: f"Calle {n} # {n}-{n}")
    ciudad = factory.SubFactory(CiudadFactory)
    codigo_postal = factory.Sequence(lambda n: f"{n:05d}")
    regimen = factory.SubFactory(RegimenFactory)
    actividad_economica = factory.SubFactory(ActividadEconomicaFactory)
    estado = EstadoSuscriptorChoices.ACTIVO
    demo_activo = False
    demo_fecha_inicio = factory.LazyFunction(timezone.now)
    demo_fecha_fin = None

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        _asegurar_config_bd_suscriptores()
        return super()._create(model_class, *args, **kwargs)


class SuscriptorEmpresaFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SuscriptorEmpresa

    suscriptor = factory.SubFactory(SuscriptorFactory)
    es_empresa_principal = True
    nit = factory.Sequence(lambda n: f"{n:09d}")
    razon_social = factory.Sequence(lambda n: f"Empresa Test {n} S.A.S.")
    telefono = factory.Sequence(lambda n: f"300{n:06d}")
    email = factory.Sequence(lambda n: f"empresa{n}@test.com")
    direccion = factory.Sequence(lambda n: f"Calle Empresa {n} # {n}-{n}")
    ciudad = factory.SubFactory(CiudadFactory)
    regimen = factory.SubFactory(RegimenFactory)
    actividad_economica = factory.SubFactory(ActividadEconomicaFactory)
    activo = True
    ia_consultas_activo = False
    ia_limite_consultas_mensual = None
    ia_consultas_vigencia_hasta = None


class SuscriptorContactoFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SuscriptorContacto

    suscriptor = factory.SubFactory(SuscriptorFactory)
    nombre = factory.Sequence(lambda n: f"Contacto Test {n}")
    telefono = factory.Sequence(lambda n: f"300{n:06d}")
    email = factory.Sequence(lambda n: f"contacto{n}@test.com")
    cargo = factory.Sequence(lambda n: f"Cargo {n}")
    activo = True


class SuscriptorRestriccionFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SuscriptorRestriccion

    suscriptor = factory.SubFactory(SuscriptorFactory)
    empresas_contratadas = 1
    usuarios_contratados = 1
    bodegas_contratadas = 1
    empleados_contratados = 20
    factura_contratadas = -1
    activo = True


class UnidadDeMedidaDianFactory(DjangoModelFactory):
    """Factory para UnidadDeMedidaDian."""

    class Meta:
        model = UnidadDeMedidaDian

    codigo = factory.LazyFunction(
        lambda: f"DIAN{hash(str(time.time())) % 10000:04d}"[:20]
    )  # Usar hash de timestamp para códigos únicos y cortos
    descripcion = factory.LazyFunction(
        lambda: f"Unidad DIAN {int(time.time() * 1000) % 10000:04d}"
    )
    faclatam_id = factory.LazyFunction(
        lambda: int(time.time() * 1000) % 100000
    )  # Usar timestamp para IDs únicos


class UnidadDeMedidaFactory(DjangoModelFactory):
    """Factory para UnidadDeMedida."""

    class Meta:
        model = UnidadDeMedida

    codigo = factory.LazyFunction(
        lambda: f"UM{hash(str(time.time())) % 10000:04d}"[:20]
    )  # Usar hash de timestamp para códigos únicos y cortos
    descripcion = factory.LazyFunction(
        lambda: f"Unidad de Medida {int(time.time() * 1000) % 10000:04d}"
    )
    dian_unidad = factory.SubFactory(UnidadDeMedidaDianFactory)


class ConfiguracionGeneralFactory(DjangoModelFactory):
    """Factory para ConfiguracionGeneral."""

    class Meta:
        model = ConfiguracionGeneral

    configuracion = factory.Sequence(lambda n: f"config_{n}")
    valor_texto = factory.Sequence(lambda n: f"valor_texto_{n}")
    valor_numero = None
