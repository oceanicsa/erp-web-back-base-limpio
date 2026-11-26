from datetime import timedelta
from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from ewoa.marketing.models.base import (
    EstadoCuponChoices,
    OrigenVisitaChoices,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
)
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.opt_out import OptOutMarketing
from ewoa.marketing.models.plantilla import PlantillaMensajeMarketing
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.models.visita import VisitaCliente


class PlantillaMensajeMarketingFactory(DjangoModelFactory):
    class Meta:
        model = PlantillaMensajeMarketing

    codigo = factory.Sequence(lambda n: f"plantilla-{n}")
    nombre = factory.Sequence(lambda n: f"Plantilla {n}")
    tipo_campania = TipoCampaniaChoices.FECHA_ESPECIAL
    asunto = "Feliz día, {{cliente}}"
    cuerpo = "Hola {{cliente}}.\n\nEn {{empresa}} queremos celebrar contigo."
    activa = True


class ReglaCampaniaFactory(DjangoModelFactory):
    class Meta:
        model = ReglaCampania

    nombre = factory.Sequence(lambda n: f"Campaña {n}")
    tipo = TipoCampaniaChoices.FECHA_ESPECIAL
    plantilla = factory.SubFactory(PlantillaMensajeMarketingFactory)
    activa = True
    tipo_descuento = TipoDescuentoChoices.PORCENTAJE
    valor_descuento = Decimal("15.00")
    vigencia_cupon_dias = 7
    frecuencia_maxima_dias = 30


class CuponFactory(DjangoModelFactory):
    class Meta:
        model = Cupon

    codigo = factory.Sequence(lambda n: f"CUP{n:05d}")
    regla = factory.SubFactory(
        ReglaCampaniaFactory,
        tipo=TipoCampaniaChoices.VISITAS,
        plantilla__tipo_campania=TipoCampaniaChoices.VISITAS,
    )
    tipo_descuento = TipoDescuentoChoices.PORCENTAJE
    valor_descuento = Decimal("15.00")
    vigencia_desde = factory.LazyFunction(timezone.localdate)
    vigencia_hasta = factory.LazyFunction(
        lambda: timezone.localdate() + timedelta(days=7)
    )
    estado = EstadoCuponChoices.EMITIDO


class VisitaClienteFactory(DjangoModelFactory):
    class Meta:
        model = VisitaCliente

    fecha = factory.LazyFunction(timezone.localdate)
    origen = OrigenVisitaChoices.MANUAL


class EnvioMarketingFactory(DjangoModelFactory):
    class Meta:
        model = EnvioMarketing

    regla = factory.SubFactory(ReglaCampaniaFactory)
    email = factory.Sequence(lambda n: f"cliente{n}@test.com")
    asunto = "Asunto de prueba"
    periodo_clave = factory.Sequence(lambda n: f"periodo-{n}")
    exito = True


class OptOutMarketingFactory(DjangoModelFactory):
    class Meta:
        model = OptOutMarketing

    email = factory.Sequence(lambda n: f"baja{n}@test.com")
