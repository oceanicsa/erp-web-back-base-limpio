from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0023_concepto_calculado_novedad"),
    ]

    operations = [
        migrations.AddField(
            model_name="piladetalle",
            name="novedad_irl",
            field=models.BooleanField(
                default=False,
                verbose_name="incapacidad laboral",
            ),
        ),
    ]
