from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0017_concepto_calculado_es_novedad"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaconceptocalculado",
            name="cantidad",
            field=models.DecimalField(
                blank=True,
                decimal_places=6,
                max_digits=20,
                null=True,
                verbose_name="cantidad",
            ),
        ),
    ]
