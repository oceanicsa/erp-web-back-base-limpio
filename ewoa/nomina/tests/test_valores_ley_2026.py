"""La migración de 2026 deja las vigencias oficiales en la empresa."""

import importlib
from datetime import date
from decimal import Decimal

import pytest
from django.apps import apps

from ewoa.contabilidad.models.uvt import Uvt
from ewoa.nomina.models import NominaConcepto, ValorLey

migracion = importlib.import_module("ewoa.nomina.migrations.0033_valores_ley_2026")


@pytest.mark.django_db
def test_migracion_actualiza_valores_oficiales_2026():
    ValorLey.objects.update_or_create(
        codigo=ValorLey.Codigo.SMLV,
        fecha=date(2026, 1, 1),
        defaults={"valor": Decimal("1423500"), "activo": True},
    )
    ValorLey.objects.update_or_create(
        codigo=ValorLey.Codigo.JORNADA_SEMANAL_HORAS,
        fecha=date(2026, 7, 16),
        defaults={"valor": Decimal("42"), "activo": True},
    )
    NominaConcepto.objects.update_or_create(
        codigo="HODF",
        defaults={
            "nombre": "Hora ordinaria diurna festiva",
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "es_sistema": True,
            "recargo_pct": Decimal("75"),
            "activo": True,
        },
    )
    Uvt.objects.filter(anio=2026).delete()

    migracion.aplicar_valores_ley_2026(apps, None)

    assert ValorLey.objects.get(
        codigo=ValorLey.Codigo.SMLV, fecha=date(2026, 1, 1)
    ).valor == Decimal("1750905")
    assert ValorLey.objects.get(
        codigo=ValorLey.Codigo.AUXILIO_TRANSPORTE, fecha=date(2026, 1, 1)
    ).valor == Decimal("249095")
    assert ValorLey.objects.get(
        codigo=ValorLey.Codigo.RECARGO_DOMINICAL, fecha=date(2026, 1, 1)
    ).valor == Decimal("80")
    assert ValorLey.objects.get(
        codigo=ValorLey.Codigo.RECARGO_DOMINICAL, fecha=date(2026, 7, 1)
    ).valor == Decimal("90")
    assert ValorLey.objects.get(
        codigo=ValorLey.Codigo.JORNADA_SEMANAL_HORAS, fecha=date(2026, 1, 1)
    ).valor == Decimal("44")
    assert ValorLey.objects.get(
        codigo=ValorLey.Codigo.JORNADA_SEMANAL_HORAS, fecha=date(2026, 7, 15)
    ).valor == Decimal("42")
    assert not ValorLey.objects.filter(
        codigo=ValorLey.Codigo.JORNADA_SEMANAL_HORAS,
        fecha=date(2026, 7, 16),
    ).exists()
    hodf = NominaConcepto.objects.get(codigo="HODF", es_sistema=True)
    assert hodf.recargo_pct == Decimal("90")
    assert Uvt.objects.get(anio=2026).valor == Decimal("52374")

    Uvt.objects.filter(anio=2026).update(valor=Decimal("1"))
    migracion.aplicar_valores_ley_2026(apps, None)
    assert Uvt.objects.get(anio=2026).valor == Decimal("1")
