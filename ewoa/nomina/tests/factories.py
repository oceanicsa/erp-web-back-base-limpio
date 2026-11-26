from datetime import date

import factory
from factory.django import DjangoModelFactory

from ewoa.common.tests.factories import TipoDeIdentificacionFactory
from ewoa.nomina.models import (
    Cargo,
    Empleado,
    EntidadNomina,
    RetiroMotivo,
    RiesgoArl,
    SubTipoCotizante,
    TipoContrato,
    TipoCotizante,
    TipoNomina,
    ValorLey,
)


class TipoNominaFactory(DjangoModelFactory):
    class Meta:
        model = TipoNomina

    descripcion = factory.Sequence(lambda n: f"Tipo nómina {n}")
    numero_periodos_mes = 2
    activo = True


class TipoContratoFactory(DjangoModelFactory):
    class Meta:
        model = TipoContrato

    descripcion = factory.Sequence(lambda n: f"Tipo contrato {n}")
    tipo_duracion = TipoContrato.TipoDuracion.INDEFINIDO
    activo = True


class TipoCotizanteFactory(DjangoModelFactory):
    class Meta:
        model = TipoCotizante

    codigo = factory.Sequence(lambda n: f"{n % 90 + 10}")
    descripcion = factory.Sequence(lambda n: f"Tipo cotizante {n}")
    activo = True


class SubTipoCotizanteFactory(DjangoModelFactory):
    class Meta:
        model = SubTipoCotizante

    codigo = factory.Sequence(lambda n: f"{n % 90 + 10}")
    descripcion = factory.Sequence(lambda n: f"Subtipo cotizante {n}")
    activo = True


class EntidadNominaFactory(DjangoModelFactory):
    class Meta:
        model = EntidadNomina

    descripcion = factory.Sequence(lambda n: f"Entidad {n}")
    nit = factory.Sequence(lambda n: str(910000000 + n))
    activo = True


class RiesgoArlFactory(DjangoModelFactory):
    class Meta:
        model = RiesgoArl

    codigo = factory.Sequence(lambda n: f"R{n}")
    descripcion = factory.Sequence(lambda n: f"Riesgo {n}")
    porcentaje = "0.5220"
    activo = True


class RetiroMotivoFactory(DjangoModelFactory):
    class Meta:
        model = RetiroMotivo

    descripcion = factory.Sequence(lambda n: f"Motivo retiro {n}")
    activo = True


class CargoFactory(DjangoModelFactory):
    class Meta:
        model = Cargo

    descripcion = factory.Sequence(lambda n: f"Cargo {n}")
    activo = True


class ValorLeyFactory(DjangoModelFactory):
    class Meta:
        model = ValorLey

    codigo = ValorLey.Codigo.SMLV
    fecha = factory.Sequence(lambda n: date(2020, 1, 1).replace(year=2020 + n))
    valor = "1300000.000000"
    activo = True


class EmpleadoFactory(DjangoModelFactory):
    class Meta:
        model = Empleado

    identificacion = factory.Sequence(lambda n: f"10{n:08d}")
    nombre1 = factory.Sequence(lambda n: f"Nombre{n}")
    apellido1 = factory.Sequence(lambda n: f"Apellido{n}")
    nombre_completo = factory.LazyAttribute(
        lambda obj: f"{obj.apellido1} {obj.nombre1}"
    )
    tipo_identificacion = factory.SubFactory(TipoDeIdentificacionFactory)
