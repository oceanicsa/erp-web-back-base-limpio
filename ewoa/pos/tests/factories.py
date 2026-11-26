"""
Factories para tests del módulo POS.
"""

import uuid
from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from ewoa.common.tests.factories import TerceroFactory, VendedoresFactory
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    FormaDePagoFactory,
    GrupoFactory,
)
from ewoa.pos.models.bodega_secciones import PosSeccionBodega, PosSeccionMesa
from ewoa.pos.models.kds import PosKdsGrupoSeccion, PosKdsSeccion
from ewoa.pos.models.recibos_ingreso_egreso import (
    PosConsecutivoReciboEgreso,
    PosConsecutivoReciboIngreso,
    PosReciboEgreso,
    PosReciboIngreso,
)


class PosKdsSeccionFactory(DjangoModelFactory):
    """Factory para PosKdsSeccion."""

    class Meta:
        model = PosKdsSeccion

    descripcion = factory.LazyFunction(lambda: f"Sección KDS {uuid.uuid4().hex[:8]}")
    activo = True
    bodega = factory.SubFactory(BodegaFactory)


class PosKdsGrupoSeccionFactory(DjangoModelFactory):
    """Factory para PosKdsGrupoSeccion."""

    class Meta:
        model = PosKdsGrupoSeccion

    seccion = factory.SubFactory(PosKdsSeccionFactory)
    grupo = factory.SubFactory(GrupoFactory)
    bodega = factory.LazyAttribute(lambda o: o.seccion.bodega)


class PosSeccionBodegaFactory(DjangoModelFactory):
    """Factory para PosSeccionBodega."""

    class Meta:
        model = PosSeccionBodega

    bodega = factory.SubFactory(BodegaFactory)
    descripcion = factory.LazyFunction(lambda: f"Sección Bodega {uuid.uuid4().hex[:8]}")
    ubicacion = "Ubicación Test"
    capacidad_mesas = 0
    activo = True


class PosSeccionMesaFactory(DjangoModelFactory):
    """Factory para PosSeccionMesa."""

    class Meta:
        model = PosSeccionMesa

    seccion_bodega = factory.SubFactory(PosSeccionBodegaFactory)
    descripcion = factory.LazyFunction(lambda: f"Sección Mesa {uuid.uuid4().hex[:8]}")
    capacidad = 0
    activo = True


class PosConsecutivoReciboIngresoFactory(DjangoModelFactory):
    """Factory para consecutivo recibo ingreso POS."""

    class Meta:
        model = PosConsecutivoReciboIngreso

    bodega = factory.SubFactory(BodegaFactory)
    consecutivo = 0


class PosConsecutivoReciboEgresoFactory(DjangoModelFactory):
    """Factory para consecutivo recibo egreso POS."""

    class Meta:
        model = PosConsecutivoReciboEgreso

    bodega = factory.SubFactory(BodegaFactory)
    consecutivo = 0


class PosReciboIngresoFactory(DjangoModelFactory):
    """Factory para recibo ingreso POS (uso en tests avanzados)."""

    class Meta:
        model = PosReciboIngreso

    bodega = factory.SubFactory(BodegaFactory)
    numero = factory.Sequence(lambda n: n + 1)
    fecha = factory.LazyFunction(timezone.localdate)
    tercero = factory.SubFactory(TerceroFactory)
    vendedor = factory.SubFactory(VendedoresFactory)
    forma_de_pago = factory.SubFactory(FormaDePagoFactory)
    valor = factory.LazyFunction(lambda: Decimal("100"))
    observaciones = ""
    anulado = False


class PosReciboEgresoFactory(DjangoModelFactory):
    """Factory para recibo egreso POS."""

    class Meta:
        model = PosReciboEgreso

    bodega = factory.SubFactory(BodegaFactory)
    numero = factory.Sequence(lambda n: n + 1)
    fecha = factory.LazyFunction(timezone.localdate)
    tercero = factory.SubFactory(TerceroFactory)
    vendedor = factory.SubFactory(VendedoresFactory)
    forma_de_pago = factory.SubFactory(FormaDePagoFactory)
    valor = factory.LazyFunction(lambda: Decimal("100"))
    observaciones = ""
    anulado = False
