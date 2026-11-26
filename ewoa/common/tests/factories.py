"""
Factories para tests del módulo common.
"""

import time
import uuid
from decimal import Decimal

import factory
from factory.django import DjangoModelFactory
from faker import Faker

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.domiciliario import Domiciliario
from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.common.models.periodo import Periodo
from ewoa.common.models.regimen import Regimen
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion, TipoTercero
from ewoa.common.models.vendedor import Vendedores

fake = Faker(["es_ES"])


class PaisFactory(DjangoModelFactory):
    """Factory para Pais."""

    class Meta:
        model = Pais

    descripcion = factory.Faker("country", locale="es_ES")
    codigo_dane = factory.LazyFunction(lambda: uuid.uuid4().hex[:3].upper())
    codigo_iso = factory.LazyFunction(lambda: uuid.uuid4().hex[:2].upper())
    faclatam_id = factory.Sequence(lambda n: n + 1)


class RegionFactory(DjangoModelFactory):
    """Factory para Region."""

    class Meta:
        model = Region

    descripcion = factory.Faker("state", locale="es_ES")
    pais = factory.LazyFunction(
        lambda: Pais.objects.order_by("?").first() or PaisFactory()
    )
    faclatam_id = factory.Sequence(lambda n: n + 1)


class CiudadFactory(DjangoModelFactory):
    """Factory para Ciudad."""

    class Meta:
        model = Ciudad

    descripcion = factory.LazyFunction(
        lambda: f"Ciudad {hash(str(time.time())) % 10000:04d}"
    )
    region = factory.LazyFunction(
        lambda: Region.objects.order_by("?").first() or RegionFactory()
    )
    codigo_dane = factory.LazyFunction(lambda: uuid.uuid4().hex[:5].upper())
    faclatam_id = factory.Sequence(lambda n: n + 1)


class TipoDeIdentificacionFactory(DjangoModelFactory):
    """Factory para TipoDeIdentificacion."""

    class Meta:
        model = TipoDeIdentificacion

    descripcion = factory.Sequence(lambda n: f"Tipo Identificación {n}")
    codigo_dian = factory.Sequence(lambda n: f"{(n % 99) + 1:02d}")
    requiere_nombre_completo = True
    reportar_direccion = True
    faclatam_id = factory.Sequence(lambda n: n + 1)


class TerceroFactory(DjangoModelFactory):
    """Factory para Tercero."""

    class Meta:
        model = Tercero

    identificacion = factory.Sequence(lambda n: f"{n:06d}")
    nombre_1 = factory.LazyFunction(lambda: (fake.first_name() or "Nombre")[:30])
    nombre_2 = factory.LazyFunction(lambda: (fake.first_name() or "")[:30])
    apellido_1 = factory.LazyFunction(lambda: (fake.last_name() or "Apellido")[:30])
    apellido_2 = factory.LazyFunction(lambda: (fake.last_name() or "")[:30])
    tipo_identificacion = factory.LazyFunction(
        lambda: TipoDeIdentificacion.objects.order_by("?").first()
        or TipoDeIdentificacionFactory()
    )
    es_proveedor = False
    es_cliente = True


class ActividadEconomicaFactory(DjangoModelFactory):
    """Factory para ActividadEconomica."""

    class Meta:
        model = ActividadEconomica

    codigo = factory.LazyFunction(
        lambda: f"AE{int(time.time() * 1000) % 10000:04d}"[:20]
    )  # Usar timestamp para códigos únicos y cortos
    descripcion = factory.LazyFunction(
        lambda: f"Actividad Económica {int(time.time() * 1000) % 10000:04d}"
    )


class RegimenFactory(DjangoModelFactory):
    """Factory para Regimen."""

    class Meta:
        model = Regimen

    descripcion = factory.Sequence(lambda n: f"Régimen {n}")


class TipoTerceroFactory(DjangoModelFactory):
    """Factory para TipoTercero."""

    class Meta:
        model = TipoTercero

    descripcion = factory.Sequence(lambda n: f"Tipo Tercero {n}")


class CentroDeCostoFactory(DjangoModelFactory):
    """Factory para CentroDeCosto."""

    class Meta:
        model = CentroDeCosto

    descripcion = factory.LazyFunction(lambda: f"Centro de Costo {uuid.uuid4()}")
    activo = True


class VendedoresFactory(DjangoModelFactory):
    """Factory para Vendedores."""

    class Meta:
        model = Vendedores

    nombre = factory.Sequence(lambda n: f"Vendedor {n}")
    telefono = factory.LazyFunction(
        lambda: f"300{fake.random_int(min=1000000, max=9999999)}"
    )
    email = factory.Faker("email", locale="es_ES")
    identificacion = factory.Sequence(lambda n: f"VEN{n:06d}")
    porcentaje_comision = factory.LazyFunction(
        lambda: Decimal("0")
    )  # Valor por defecto
    # activo usa el valor por defecto del modelo (True)
    codigo_externo = factory.Sequence(lambda n: f"V{n:03d}")


class DomiciliarioFactory(DjangoModelFactory):
    """Factory para Domiciliario."""

    class Meta:
        model = Domiciliario

    nombre = factory.Sequence(lambda n: f"Domiciliario {n}")
    telefono = factory.LazyFunction(
        lambda: f"300{fake.random_int(min=1000000, max=9999999)}"
    )
    identificacion = factory.Sequence(lambda n: f"DOM{n:06d}")


class PeriodoFactory(DjangoModelFactory):
    """Factory para Periodo."""

    class Meta:
        model = Periodo

    anio = factory.Sequence(lambda n: 2020 + (n % 50))  # Años únicos entre 2020-2069
    mes = factory.Sequence(lambda n: (n % 12) + 1)  # Meses únicos 1-12
    estado = 1  # EstadoPeriodoChoices.ABIERTO por defecto
