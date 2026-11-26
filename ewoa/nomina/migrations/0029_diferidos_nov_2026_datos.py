from datetime import date
from decimal import Decimal

from django.db import migrations


def _asegurar(apps, schema_editor):
    concepto = apps.get_model("nomina", "NominaConcepto")
    concepto.objects.update_or_create(
        codigo="DEDUCCION_POR_SUBSANAR",
        defaults={
            "nombre": "Deducción por subsanar",
            "descripcion": (
                "Saldo que no cupo en la nómina anterior "
                "y se descuenta en este período"
            ),
            "tipo": "deduccion",
            "clase": "empleado",
            "salarial": False,
            "afecta_ibc": False,
            "afecta_cesantias": False,
            "afecta_prima": False,
            "afecta_vacaciones": False,
            "tipo_valor": "manual",
            "es_sistema": True,
            "emite_d2": True,
            "activo": True,
        },
    )
    tipo = apps.get_model("nomina", "TipoNovedadPila")
    tipo.objects.update_or_create(
        codigo="LMA",
        defaults={
            "descripcion": "Licencia de maternidad o paternidad",
            "activo": True,
        },
    )
    rango = apps.get_model("nomina", "TablaRangoLey")
    vigencia = date(2026, 1, 1)
    for cant, pct in (
        (Decimal("1"), Decimal("4")),
        (Decimal("3"), Decimal("10")),
        (Decimal("999"), Decimal("12")),
    ):
        rango.objects.update_or_create(
            codigo="SALUD_PENSIONADO",
            fecha=vigencia,
            cant_smmlv=cant,
            defaults={"porcentaje": pct, "activo": True},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0028_diferidos_nov_2026"),
    ]

    operations = [
        migrations.RunPython(_asegurar, migrations.RunPython.noop),
    ]
