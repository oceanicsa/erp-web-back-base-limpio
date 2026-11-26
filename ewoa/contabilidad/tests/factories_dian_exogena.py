from decimal import Decimal

import factory
from factory.django import DjangoModelFactory

from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaColumnaDestino,
    DianExogenaConcepto,
    DianExogenaCuentaContable,
    DianExogenaFormato,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory


class DianExogenaFormatoFactory(DjangoModelFactory):
    class Meta:
        model = DianExogenaFormato
        django_get_or_create = ("formato",)

    formato = factory.Sequence(lambda n: 9000 + n)
    descripcion = factory.Sequence(lambda n: f"Formato exógena {n}")
    version = 1
    cuantia_minima_uvts = Decimal("0")
    activo = True


class DianExogenaConceptoFactory(DjangoModelFactory):
    class Meta:
        model = DianExogenaConcepto

    formato = factory.SubFactory(DianExogenaFormatoFactory)
    concepto = factory.Sequence(lambda n: n + 1)
    descripcion = factory.Sequence(lambda n: f"Concepto exógena {n}")
    aplica_cuantia_minima = False
    activo = True


class DianExogenaCuentaContableFactory(DjangoModelFactory):
    class Meta:
        model = DianExogenaCuentaContable

    concepto = factory.SubFactory(DianExogenaConceptoFactory)
    cuenta_contable = factory.SubFactory(
        PlanDeCuentasFactory,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    modo_calculo_valor = "I"


class DianExogenaColumnaDestinoFactory(DjangoModelFactory):
    class Meta:
        model = DianExogenaColumnaDestino
        django_get_or_create = ("formato", "columna")

    formato = factory.SubFactory(DianExogenaFormatoFactory)
    columna = "M"
    descripcion = factory.Sequence(lambda n: f"Columna destino {n}")
