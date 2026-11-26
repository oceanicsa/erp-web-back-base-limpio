from datetime import date
from decimal import Decimal

from django.db import migrations, models

_FECHA = date(2026, 1, 1)


def aplicar_apoyo_lectiva(apps, schema_editor):
    valor_ley = apps.get_model("nomina", "ValorLey")
    valor_ley.objects.update_or_create(
        codigo="PCT_APOYO_LECTIVA",
        fecha=_FECHA,
        defaults={"valor": Decimal("75"), "activo": True},
    )


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0033_valores_ley_2026"),
    ]

    operations = [
        migrations.AlterField(
            model_name="valorley",
            name="codigo",
            field=models.CharField(
                choices=[
                    ("SMLV", "Salario mínimo legal vigente"),
                    ("PCT_SALUD_EMPLEADO", "% Salud empleado"),
                    ("PCT_SALUD_EMPLEADOR", "% Salud empleador"),
                    ("PCT_PENSION_EMPLEADO", "% Pensión empleado"),
                    ("PCT_PENSION_EMPLEADOR", "% Pensión empleador"),
                    ("AUXILIO_TRANSPORTE", "Auxilio de transporte"),
                    ("RECARGO_HE_DIURNA", "Recargo HE diurna"),
                    ("RECARGO_HE_NOCTURNA", "Recargo HE nocturna"),
                    ("RECARGO_DOMINICAL", "Recargo dominical / festivo"),
                    ("TOPE_IBC_MIN_SMMLV", "Tope IBC mínimo (SMMLV)"),
                    ("TOPE_IBC_MAX_SMMLV", "Tope IBC máximo (SMMLV)"),
                    ("TOPE_AUXILIO_SMMLV", "Tope auxilio transporte (SMMLV)"),
                    ("PCT_INTEGRAL_IBC", "% IBC salario integral"),
                    ("JORNADA_SEMANAL_HORAS", "Jornada semanal (horas)"),
                    ("PCT_SENA", "% SENA"),
                    ("PCT_ICBF", "% ICBF"),
                    ("PCT_CCF", "% Caja de compensación"),
                    ("TOPE_EMBARGO_FRACCION", "Tope embargo (fracción)"),
                    ("PCT_CESANTIAS", "% Cesantías"),
                    ("PCT_INT_CESANTIAS", "% Intereses de cesantías"),
                    ("PCT_PRIMA", "% Prima"),
                    ("PCT_VACACIONES", "% Vacaciones"),
                    (
                        "PCT_APOYO_LECTIVA",
                        "% Apoyo de sostenimiento lectiva",
                    ),
                ],
                db_index=True,
                max_length=40,
                verbose_name="código",
            ),
        ),
        migrations.RunPython(aplicar_apoyo_lectiva, migrations.RunPython.noop),
    ]
